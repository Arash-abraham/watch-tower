#!/usr/bin/env python3
"""Asset Intelligence CLI: discovery jobs, monitoring, notifications.

Everything is manual and passive by default, mirroring ``discover.py``:

  asset_intel.py providers                      provider health/status
  asset_intel.py ingest-scopes -s SRC -p SLUG   inventory declared scopes
  asset_intel.py discover -s SRC -p SLUG        run a passive discovery job
  asset_intel.py monitor                        certificate expiry + stale assets
  asset_intel.py notify [--force]               flush the event digest

Discovery targets are derived from the program's explicit wildcard
in-scope roots (never from out-of-scope or discovered assets). DNS
resolution is active and therefore excluded from these commands: the
DNS provider only runs when invoked programmatically with
``allow_active=True`` for an IN_SCOPE asset.
"""

import argparse
import logging
import sys

from config import config
from core.asset_intelligence.engine import AssetIntelligenceEngine
from core.asset_intelligence.jobs.discovery_job import DiscoveryJobRunner
from core.asset_intelligence.jobs.monitoring_job import MonitoringRunner
from core.asset_intelligence.notifications import flush_notifications
from core.asset_intelligence.providers.registry import default_registry
from core.discovery import scope_roots
from database import db

log = logging.getLogger("asset_intel")

DEFAULT_PROVIDERS = ("crtsh", "crtsh-certificates")


def _load_program(database, source: str, slug: str) -> dict:
    program = database[db.PROGRAMS].find_one({"source": source, "slug": slug, "active": True})
    if not program:
        raise ValueError("active program not found; sync it first")
    return program


def cmd_providers(_args) -> int:
    registry = default_registry()
    for status in registry.statuses():
        state = "ready" if status["available"] else f"unavailable ({status['detail']})"
        print(f"{status['provider']:>20}  {state}")
    return 0


def cmd_ingest_scopes(args) -> int:
    database = db.get_db()
    program = _load_program(database, args.source, args.program)
    engine = AssetIntelligenceEngine(database, inactive_after_misses=config.ASSET_INACTIVE_AFTER_MISSES or 3)
    counts = engine.ingest_program_scopes(program)
    log.info("declared scopes ingested: %(assets)s assets, %(rejected)s rejected entries", counts)
    return 0


def cmd_discover(args) -> int:
    database = db.get_db()
    program = _load_program(database, args.source, args.program)
    registry = default_registry()
    engine = AssetIntelligenceEngine(database, inactive_after_misses=config.ASSET_INACTIVE_AFTER_MISSES or 3)
    runner = DiscoveryJobRunner(database, registry=registry, engine=engine)

    providers = args.provider or [
        name for name in DEFAULT_PROVIDERS
        if (p := registry.get(name)) and p.get_provider_status().available
    ]
    unavailable = [name for name in providers
                   if not (p := registry.get(name)) or not p.get_provider_status().available]
    if unavailable:
        for name in unavailable:
            provider = registry.get(name)
            detail = provider.get_provider_status().detail if provider else "unknown provider"
            log.error("provider %s is not usable: %s", name, detail)
        return 1

    all_roots, _exclusions = scope_roots(program)
    if not all_roots:
        log.warning("program has no explicit wildcard in-scope roots; nothing to discover")
        return 1
    roots = all_roots
    if args.target:
        target = args.target.lower().strip().rstrip(".")
        if target not in all_roots:
            log.error("target %s is not an explicit wildcard in-scope root of this program", target)
            return 1
        roots = {target}

    # Also inventory the declared scopes so classification has anchors.
    engine.ingest_program_scopes(program)

    exit_code = 0
    for root in sorted(roots):
        job = runner.create_job(program, providers, root)
        job = runner.run_job(job["_id"], program)
        log.info("job %s [%s] %s: %s assets, errors=%s",
                 job["_id"], root, job["status"], job["discovered_count"], len(job.get("errors") or []))
        if job["status"] in {"FAILED"}:
            exit_code = 1

    # Drain jobs queued through the API for this program (targets were
    # validated against the program's wildcard in-scope roots on
    # creation; re-check here in case the scope changed since).
    from core.asset_intelligence.store import DISCOVERY_JOBS

    queued = list(database[DISCOVERY_JOBS].find(
        {"status": "QUEUED", "source": program.get("source"), "slug": program.get("slug")}))
    for job in queued:
        if job.get("target") not in all_roots:
            log.warning("skipping queued job %s: target %s is no longer an in-scope wildcard root",
                        job["_id"], job.get("target"))
            continue
        job = runner.run_job(job["_id"], program)
        log.info("queued job %s [%s] %s: %s assets",
                 job["_id"], job.get("target"), job["status"], job["discovered_count"])
        if job["status"] == "FAILED":
            exit_code = 1
    return exit_code


def cmd_monitor(args) -> int:
    database = db.get_db()
    engine = AssetIntelligenceEngine(database, inactive_after_misses=config.ASSET_INACTIVE_AFTER_MISSES or 3)
    runner = MonitoringRunner(database, engine=engine)
    expiring = runner.scan_certificate_expiry(days=args.expiry_days or config.ASSET_CERT_EXPIRY_DAYS or 30)
    stale = engine.mark_stale_assets()
    log.info("monitoring: %s certificate(s) expiring, %s asset(s) marked inactive", expiring, stale)
    return 0


def cmd_notify(args) -> int:
    database = db.get_db()
    result = flush_notifications(database, force=args.force)
    if result.get("skipped"):
        log.info("notifications skipped: %s", result["skipped"])
    else:
        log.info("notifications: %s event(s) delivered to %s channel(s)", result["events"], result["sent"])
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("providers", help="show discovery provider status")

    ingest = sub.add_parser("ingest-scopes", help="inventory a program's declared scopes")
    ingest.add_argument("-s", "--source", required=True)
    ingest.add_argument("-p", "--program", required=True)

    discover = sub.add_parser("discover", help="run a passive discovery job for a program")
    discover.add_argument("-s", "--source", required=True)
    discover.add_argument("-p", "--program", required=True)
    discover.add_argument("--provider", action="append",
                          help="provider name (repeatable; default: available passive providers)")
    discover.add_argument("--target", help="restrict to one wildcard in-scope root")

    monitor = sub.add_parser("monitor", help="certificate expiry scan + stale asset transitions")
    monitor.add_argument("--expiry-days", type=int, default=None)

    notify = sub.add_parser("notify", help="send the pending asset event digest")
    notify.add_argument("--force", action="store_true", help="ignore the cooldown")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    handlers = {
        "providers": cmd_providers,
        "ingest-scopes": cmd_ingest_scopes,
        "discover": cmd_discover,
        "monitor": cmd_monitor,
        "notify": cmd_notify,
    }
    try:
        return handlers[args.command](args)
    except Exception as exc:  # noqa: BLE001 — CLI boundary
        log.error("%s failed: %s", args.command, exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
