#!/usr/bin/env python3
"""Watch Tower collector — the single entry point of the Python core.

Examples
--------
Run one sync of every configured source and send notifications::

    python monitor.py --once

Run in the background, every 30 minutes::

    python monitor.py --watch --interval 1800

Only Bugcrowd, from a local copy of the dataset (offline/CI)::

    python monitor.py --once --sources bugcrowd --input-dir ./tests/fixtures

Sync the hand-written JSON programs in ``programs/`` and never notify::

    python monitor.py --once --local --no-notify
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time

from pymongo.errors import PyMongoError

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from config import config  # noqa: E402
from core import notifier  # noqa: E402
from core.diff import utcnow  # noqa: E402
from core.normalizer import SUPPORTED_SOURCES, normalize_local, normalize_many  # noqa: E402
from core.sources import SOURCE_FILES, fetch_source, load_source_file  # noqa: E402
from database import db  # noqa: E402

log = logging.getLogger("watchtower")

LOCAL_SOURCE = "local"
_running = True


def setup_logging(level: str | None = None) -> None:
    # urllib3 debug logs include credential-bearing Telegram/webhook paths.
    logging.getLogger("urllib3.connectionpool").setLevel(logging.WARNING)
    logging.basicConfig(
        level=getattr(logging, (level or config.LOG_LEVEL or "INFO").upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def parse_sources(raw: list[str] | None) -> list[str]:
    if not raw:
        return list(config.SOURCES)
    sources: list[str] = []
    for item in raw:
        for part in item.split(","):
            part = part.strip().lower()
            if part and part not in sources:
                sources.append(part)
    unknown = [s for s in sources if s not in SOURCE_FILES and s != LOCAL_SOURCE]
    if unknown:
        raise SystemExit(f"unknown source(s): {', '.join(unknown)}. Known: {', '.join(SUPPORTED_SOURCES)}")
    return sources


def load_local_programs(directory: str | None = None) -> list[dict]:
    directory = directory or os.path.join(config.WATCH_DIR or config["WATCH_DIR"], "programs")
    if not os.path.isdir(directory):
        log.warning("local program directory not found: %s", directory)
        return []

    programs: list[dict] = []
    for filename in sorted(os.listdir(directory)):
        if not filename.endswith(".json"):
            continue
        path = os.path.join(directory, filename)
        try:
            import json

            with open(path, "r", encoding="utf-8") as handle:
                programs.append(normalize_local(LOCAL_SOURCE, json.load(handle)))
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the sync
            log.error("skipping %s: %s", path, exc)
    return programs


def _collect_programs(source: str, args) -> list[dict]:
    """Load and normalise one source (network or disk)."""
    if source == LOCAL_SOURCE:
        return load_local_programs(args.local_dir)

    if args.input_dir:
        path = os.path.join(args.input_dir, SOURCE_FILES[source])
        raw = load_source_file(source, path)
    else:
        raw = fetch_source(source, base_url=args.base_url)

    programs = normalize_many(source, raw)

    # Use the source-specific count when available; otherwise, fall back to max_programs.
    # Reject negative limits before slicing the program list.
    
    source_count = getattr(args, f"{source}_count", None)

    if source_count is None:
        source_count = args.max_programs

    if source_count is not None:
        if source_count < 0:
            raise ValueError("Program count cannot be negative")

        programs = programs[:source_count]
    return programs


def run_source(source: str, args) -> dict:
    """Sync one source. Never raises: failures are reported and recorded."""
    started = utcnow()

    try:
        programs = _collect_programs(source, args)
    except Exception as exc:  # noqa: BLE001 - network/parse problems must not kill the loop
        log.error("could not collect %s: %s", source, exc)
        if not args.dry_run:
            try:
                db.record_failed_run(source, started, str(exc))
            except Exception:  # noqa: BLE001 - database may be down too
                log.debug("could not record the failed run", exc_info=True)
        return {"source": source, "error": str(exc), "changes": []}

    if args.dry_run:
        conflicts = sum(1 for program in programs if set(program["scopes"]) & set(program["outScopes"]))
        log.info(
            "[dry-run] %s: %s programs, %s assets, %s with scope conflicts",
            source,
            len(programs),
            sum(len(program["scopes"]) for program in programs),
            conflicts,
        )
        return {"source": source, "dry_run": True, "programs": len(programs), "changes": []}

    try:
        channels = () if args.no_notify else notifier.configured_channels()
        summary = db.sync_programs(source, programs, notification_channels=channels)
    except Exception as exc:  # noqa: BLE001 - one bad source must not stop the others
        log.exception("sync failed for %s", source)
        try:
            db.record_failed_run(source, started, str(exc))
        except Exception:  # noqa: BLE001
            log.debug("could not record the failed run", exc_info=True)
        return {"source": source, "error": str(exc), "changes": []}

    return summary


def deliver_notifications() -> int:
    """Drain queued batches, leaving failed deliveries for the next run."""
    failures = 0
    batch_size = max(1, config.NOTIFY_MAX_ITEMS or 40)
    for channel in notifier.configured_channels():
        delivered = 0
        try:
            while changes := db.pending_notifications(channel, batch_size):
                if not notifier.send(channel, notifier.build_message(changes)):
                    failures += 1
                    log.warning("%s alerts remain queued for the next run", channel)
                    break
                db.acknowledge_notifications(channel, [change["_id"] for change in changes])
                delivered += len(changes)
        except PyMongoError:
            failures += 1
            log.error("could not read or acknowledge %s alerts in MongoDB", channel)
        if delivered:
            log.info("%s: delivered %s alert(s)", channel, delivered)
    return failures


def test_notifications() -> int:
    channels = notifier.configured_channels()
    if not channels:
        log.error("no notification channel configured; set the Telegram token and chat ID and/or the Discord webhook")
        return 1
    failed = False
    for channel in channels:
        sent = notifier.send(channel, "WATCH TOWER — notification test")
        log.info("%s notification test: %s", channel, "sent" if sent else "failed")
        failed = failed or not sent
    return int(failed)


def run_scope_intelligence(source: str, *, failed: bool = False, error: str | None = None):
    """Module 02: version, diff and score the scope of one source's programs.

    Failures here must never break the main sync; everything is
    wrapped. A failed source collection is recorded as a health event
    and NEVER treated as a scope removal.
    """
    try:
        from core.scope_intelligence import impact as scope_impact
        from core.scope_intelligence.differ import diff_snapshots
        from core.scope_intelligence.engine import ScopeIntelligenceEngine
        from database.db import get_db

        database = get_db()
        engine = ScopeIntelligenceEngine(
            database,
            async_impact_threshold=config.SCOPE_ASYNC_IMPACT_THRESHOLD or 2000,
        )
        if failed:
            engine.record_source_failure(source, error or "collection failed")
            return None

        programs = versions = events = 0
        for program in database["programs"].find({"source": source}):
            summary = engine.process_program(program)
            programs += 1
            if summary.get("created_version"):
                versions += 1
            events += summary.get("events", 0)
        engine.record_source_success(source, programs=programs)
        engine.drain_refresh_requests(source=source)
        scope_impact.run_queued_impacts(database, engine.snapshots, differ=diff_snapshots)
        if versions or events:
            log.info("scope intelligence %s: %s new version(s), %s event(s)", source, versions, events)
        return {"programs": programs, "versions": versions, "events": events}
    except Exception:  # noqa: BLE001 - scope intel must never break the sync
        log.exception("scope intelligence failed for %s", source)
        return None


def run_technology_intelligence():
    """Module 03: drain queued fingerprint jobs and refresh exposure.

    Passive by default — active HTTP fingerprinting only happens for
    queued jobs whose targets the Module 02 evaluator confirms as
    IN_SCOPE at run time. Failures here must never break the sync.
    """
    try:
        from core.technology_intelligence import advisories as tech_advisories
        from core.technology_intelligence.engine import TechnologyIntelligenceEngine
        from core.technology_intelligence.jobs import FingerprintJobQueue
        from database.db import get_db

        database = get_db()
        engine = TechnologyIntelligenceEngine(database, settings={
            "confidence_change_threshold": config.TECH_CONFIDENCE_CHANGE_THRESHOLD or 0.15,
            "removal_miss_threshold": config.TECH_REMOVAL_MISS_THRESHOLD or 3,
            "fetch_timeout": config.TECH_FETCH_TIMEOUT or 10,
            "fetch_max_bytes": config.TECH_FETCH_MAX_BYTES or 512000,
            "fetch_max_redirects": config.TECH_FETCH_MAX_REDIRECTS or 3,
            "custom_signature_path": config.TECH_SIGNATURE_PATH,
        })
        queue = FingerprintJobQueue(
            database, engine,
            max_attempts=config.TECH_JOB_MAX_ATTEMPTS or 3,
            program_asset_limit=config.TECH_PROGRAM_JOB_ASSET_LIMIT or 25,
            refresh_interval_hours=config.TECH_FINGERPRINT_INTERVAL_HOURS or 24,
        )
        stats = queue.drain(limit=config.TECH_JOB_DRAIN_LIMIT or 10)
        exposure = tech_advisories.recompute_exposure(database)
        if stats["processed"] or exposure["labeled"]:
            log.info("technology intelligence: %s job(s) processed, %s observation(s) labeled",
                     stats["processed"], exposure["labeled"])
        return {"jobs": stats, "exposure": exposure}
    except Exception:  # noqa: BLE001 - tech intel must never break the sync
        log.exception("technology intelligence run failed")
        return None


def run_smart_intelligence():
    """Module 04: ingest, correlate and score cross-module events.

    Fault-isolated: a failure here never breaks collection or the
    other intelligence modules.
    """
    try:
        from core.intelligence.engine import SmartIntelligenceEngine
        from database.db import get_db

        engine = SmartIntelligenceEngine(
            get_db(),
            dedup_window_hours=config.INTEL_DEDUP_WINDOW_HOURS,
            correlation_window_hours=config.INTEL_CORRELATION_WINDOW_HOURS,
            weights=config.INTEL_WEIGHTS,
            auto_reopen=config.INTEL_AUTO_REOPEN,
        )
        summary = engine.run_cycle()
        log.info("smart intelligence: %s group(s), incidents %s",
                 summary.get("groups"), summary.get("incidents"))
        return summary
    except Exception:  # noqa: BLE001 - module isolation (same as Modules 02/03)
        log.exception("smart intelligence run failed")
        return None


def run_program_intelligence():
    """Module 06: refresh program profiles, opportunities and scores.
    Fault-isolated like Modules 02-05; performs no target traffic."""
    try:
        from core.program_intelligence import engine as program_intel_engine
        from database.db import get_db

        database = get_db()
        requests = program_intel_engine.process_sync_requests(database)
        log.info("program intelligence requests: %s", requests)
        results = program_intel_engine.sync_all(database)
        log.info("program intelligence: %s program(s) synced, %s failure(s)",
                 results.get("synced"), results.get("failed"))
        return results
    except Exception:  # noqa: BLE001 - module isolation
        log.exception("program intelligence run failed")
        return None


def run_recon():
    """Module 05: enqueue due schedules, recover interrupted runs and
    execute queued workflow runs. Fault-isolated like Modules 02-04."""
    try:
        from core.recon import kill_switch, scheduler
        from core.recon.engine import WorkflowEngine
        from database.db import get_db

        database = get_db()
        engine = WorkflowEngine(database)
        recovered = engine.recover_interrupted()
        if recovered.get("requeued") or recovered.get("failed"):
            log.info("recon recovery: %s requeued, %s failed",
                     recovered.get("requeued"), recovered.get("failed"))
        created = scheduler.enqueue_due(database, engine)
        if created:
            log.info("recon scheduler: %s run(s) enqueued", len(created))
        processed = engine.process_queued(limit=1)
        for run in processed:
            log.info("recon run %s finished with status %s", run.get("_id"), run.get("status"))
        return {"scheduled": len(created), "processed": len(processed),
                "recovered": recovered}
    except Exception:  # noqa: BLE001 - module isolation
        log.exception("recon automation run failed")
        return None


def run_once(sources: list[str], args) -> int:
    failures = 0
    totals = {"inserted": 0, "updated": 0, "deactivated": 0, "changes": 0}

    for source in sources:
        summary = run_source(source, args)
        if summary.get("error"):
            failures += 1
            if not args.dry_run and not getattr(args, "no_scope_intel", False):
                run_scope_intelligence(source, failed=True, error=summary.get("error"))
            continue
        totals["inserted"] += summary.get("inserted", 0)
        totals["updated"] += summary.get("updated", 0)
        totals["deactivated"] += summary.get("deactivated", 0)
        totals["changes"] += len(summary.get("changes") or [])
        if not args.dry_run and not getattr(args, "no_scope_intel", False) and not summary.get("dry_run"):
            run_scope_intelligence(source)

    log.info(
        "run finished: +%s new, ~%s updated, %s deactivated, %s change(s), %s failure(s)",
        totals["inserted"],
        totals["updated"],
        totals["deactivated"],
        totals["changes"],
        failures,
    )
    if not args.dry_run and not getattr(args, "no_tech_intel", False):
        run_technology_intelligence()
    if not args.dry_run and not getattr(args, "no_smart_intel", False):
        run_smart_intelligence()
    if not args.dry_run and not getattr(args, "no_recon", False):
        run_recon()
    if not args.dry_run and not getattr(args, "no_program_intel", False):
        run_program_intelligence()
    if not args.no_notify and not args.dry_run:
        failures += deliver_notifications()
        if not getattr(args, "no_scope_intel", False):
            try:
                from core.scope_intelligence import notifications as scope_notifications
                from database.db import get_db

                scope_notifications.flush_notifications(get_db())
            except Exception:  # noqa: BLE001 - notification issues must not fail the run
                log.exception("scope notification digest failed")
        if not getattr(args, "no_tech_intel", False):
            try:
                from core.technology_intelligence import notifications as tech_notifications
                from database.db import get_db

                tech_notifications.send_digest(get_db())
            except Exception:  # noqa: BLE001 - notification issues must not fail the run
                log.exception("technology notification digest failed")
        if not getattr(args, "no_smart_intel", False):
            try:
                from core.intelligence import notifications as intel_notifications
                from database.db import get_db

                intel_notifications.send_digest(
                    get_db(),
                    min_priority=config.INTEL_NOTIFY_MIN_PRIORITY,
                    max_items=config.INTEL_NOTIFY_MAX_ITEMS,
                    cooldown_seconds=config.INTEL_NOTIFY_COOLDOWN_SECONDS,
                )
            except Exception:  # noqa: BLE001 - notification issues must not fail the run
                log.exception("intelligence notification digest failed")
        if not getattr(args, "no_program_intel", False):
            try:
                from core.program_intelligence import notifications as pi_notifications
                from database.db import get_db

                pi_notifications.send_digest(get_db())
            except Exception:  # noqa: BLE001 - notification issues must not fail the run
                log.exception("program intelligence notification digest failed")
        try:
            from core.findings import notifications as finding_notifications
            from database.db import get_db

            finding_notifications.send_pending(get_db())
        except Exception:  # noqa: BLE001 - notification issues must not fail the run
            log.exception("findings notification digest failed")
    return 1 if failures else 0


def _stop(signum, frame):  # noqa: ARG001
    global _running
    _running = False
    log.info("stop signal received, finishing current run...")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Watch Tower collector")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--test-notifications", action="store_true", help="send a test message to configured channels and exit")
    mode.add_argument("--once", action="store_true", help="run a single sync (default)")
    mode.add_argument("--watch", action="store_true", help="run forever, syncing on an interval")
    parser.add_argument("--interval", type=int, default=None, help="seconds between runs in --watch mode")
    parser.add_argument("--sources", action="append", help="comma separated list (default: all configured)")
    parser.add_argument("--local", action="store_true", help="also sync the local programs/ directory")
    parser.add_argument("--local-dir", default=None, help="directory containing local program JSON files")
    parser.add_argument("--input-dir", default=os.getenv("INPUT_DIR"), help="read datasets from disk instead of the network")
    parser.add_argument("--base-url", default=None, help="override the dataset base URL")
    parser.add_argument("--max-programs", type=int, default=None, help="limit programs per source (debugging)")
    parser.add_argument("--no-notify", action="store_true", help="never send notifications")
    parser.add_argument("--no-scope-intel", action="store_true", help="skip the scope intelligence pipeline (Module 02)")
    parser.add_argument("--no-tech-intel", action="store_true", help="skip the technology intelligence pipeline (Module 03)")
    parser.add_argument("--no-smart-intel", action="store_true", help="skip the smart intelligence pipeline (Module 04)")
    parser.add_argument("--no-recon", action="store_true", help="skip the recon automation pipeline (Module 05)")
    parser.add_argument("--no-program-intel", action="store_true", help="skip the program intelligence pipeline (Module 06)")
    parser.add_argument("--dry-run", action="store_true", help="fetch + normalise only, no database writes")
    parser.add_argument("--log-level", default=None)
    
    # Define source-specific program count limits for each platform.
    parser.add_argument("--bugcrowd-count", type=int, default=None)
    parser.add_argument("--hackerone-count", type=int, default=None)
    parser.add_argument("--yeswehack-count", type=int, default=None)
    parser.add_argument("--intigriti-count", type=int, default=None)

    args = parser.parse_args(argv)

    setup_logging(args.log_level)
    if args.test_notifications:
        if args.no_notify or args.dry_run:
            parser.error("--test-notifications cannot be combined with --no-notify or --dry-run")
        return test_notifications()

    sources = parse_sources(args.sources)
    if args.local and LOCAL_SOURCE not in sources:
        sources.append(LOCAL_SOURCE)

    if args.dry_run:
        log.info("dry-run mode: nothing will be written to MongoDB")

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    if not args.watch:
        return run_once(sources, args)

    interval = args.interval or config.SCAN_INTERVAL_SECONDS or 1800
    log.info("watch mode: %s, every %ss", ", ".join(sources), interval)
    while _running:
        run_once(sources, args)
        deadline = time.time() + interval
        while _running and time.time() < deadline:
            time.sleep(1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
