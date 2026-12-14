#!/usr/bin/env python3
"""Technology intelligence CLI (Module 03).

Examples:
    python tech_intel.py status
    python tech_intel.py signatures --validate
    python tech_intel.py fingerprint --asset www.example.com --program <program_id>
    python tech_intel.py jobs --drain
    python tech_intel.py advisories --refresh
    python tech_intel.py exposure --recompute
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from config import config


def _get_db():
    from database.db import get_db
    return get_db()


def _engine(db):
    from core.technology_intelligence.engine import TechnologyIntelligenceEngine
    return TechnologyIntelligenceEngine(db, settings={
        "confidence_change_threshold": config.TECH_CONFIDENCE_CHANGE_THRESHOLD or 0.15,
        "removal_miss_threshold": config.TECH_REMOVAL_MISS_THRESHOLD or 3,
        "fetch_timeout": config.TECH_FETCH_TIMEOUT or 10,
        "fetch_max_bytes": config.TECH_FETCH_MAX_BYTES or 512000,
        "fetch_max_redirects": config.TECH_FETCH_MAX_REDIRECTS or 3,
        "custom_signature_path": config.TECH_SIGNATURE_PATH,
    })


def cmd_status(args) -> int:
    db = _get_db()
    engine = _engine(db)
    payload = engine.stats()
    payload["providers"] = [p.get_status() for p in engine.providers]
    print(json.dumps(payload, indent=2, default=str))
    return 0


def cmd_signatures(args) -> int:
    from core.technology_intelligence.signatures import load_signatures
    signatures, problems = load_signatures(config.TECH_SIGNATURE_PATH)
    if args.validate:
        for problem in problems:
            print(f"PROBLEM: {problem}")
        print(f"{len(signatures)} valid signature(s), {len(problems)} problem(s)")
        return 1 if problems else 0
    for sig in signatures:
        state = "enabled" if sig["enabled"] else "DISABLED"
        print(f"{sig['id']:40s} {sig['technology']:28s} {sig['category']:20s} "
              f"{sig['match_type']:18s} w={sig['confidence_weight']:.2f} [{state}]")
    return 0


def cmd_fingerprint(args) -> int:
    from core.asset_intelligence.store import ASSETS
    from core.technology_intelligence.jobs import FingerprintJobQueue
    db = _get_db()
    engine = _engine(db)
    queue = FingerprintJobQueue(db, engine,
                                max_attempts=config.TECH_JOB_MAX_ATTEMPTS or 3,
                                program_asset_limit=config.TECH_PROGRAM_JOB_ASSET_LIMIT or 25,
                                refresh_interval_hours=0 if args.force else
                                (config.TECH_FINGERPRINT_INTERVAL_HOURS or 24))
    if args.asset:
        asset = db[ASSETS].find_one({"asset_type": "SUBDOMAIN",
                                     "canonical_value": args.asset.lower()})
        if asset is None:
            print(f"asset not found in inventory: {args.asset}", file=sys.stderr)
            return 1
        program_id = args.program or (asset.get("program_ids") or [None])[0]
        if program_id is None:
            print("asset has no program association; pass --program", file=sys.stderr)
            return 1
        job, created = queue.enqueue_asset(asset["_id"], program_id=program_id,
                                           priority=args.priority, requested_by="cli")
    else:
        job, created = queue.enqueue_program(args.program, priority=args.priority,
                                             requested_by="cli")
    print(f"job {job['_id']} {'created' if created else 'already queued'} "
          f"({job['job_type']}, priority {job['priority']})")
    if args.run:
        stats = queue.drain(limit=args.limit)
        print(json.dumps(stats, indent=2, default=str))
    return 0


def cmd_jobs(args) -> int:
    from core.technology_intelligence.jobs import FingerprintJobQueue
    from core.technology_intelligence.store import FINGERPRINT_JOBS
    db = _get_db()
    if args.drain:
        queue = FingerprintJobQueue(db, _engine(db),
                                    max_attempts=config.TECH_JOB_MAX_ATTEMPTS or 3,
                                    program_asset_limit=config.TECH_PROGRAM_JOB_ASSET_LIMIT or 25,
                                    refresh_interval_hours=config.TECH_FINGERPRINT_INTERVAL_HOURS or 24)
        print(json.dumps(queue.drain(limit=args.limit), indent=2, default=str))
        return 0
    for job in db[FINGERPRINT_JOBS].find({}, sort=[("created_at", -1)]).limit(args.limit):
        print(f"{str(job['_id']):26s} {job['job_type']:8s} {job['status']:10s} "
              f"prio={job.get('priority')} attempts={job.get('attempts')} "
              f"error={job.get('error') or '-'}")
    return 0


def cmd_advisories(args) -> int:
    from core.technology_intelligence import advisories
    db = _get_db()
    if args.refresh:
        summary = advisories.refresh(
            db, sources=config.TECH_ADVISORY_SOURCES or ["osv", "ghsa"],
            technologies=[t.lower() for t in args.technology] or None)
        print(json.dumps(summary, indent=2, default=str))
        return 1 if summary["errors"] and not summary["fetched"] else 0
    from core.technology_intelligence.store import TECHNOLOGY_ADVISORIES
    for adv in db[TECHNOLOGY_ADVISORIES].find({}, sort=[("fetched_at", -1)]).limit(args.limit):
        print(f"{adv['source']:5s} {adv['advisory_id']:24s} {adv['technology']:20s} "
              f"{(adv.get('summary') or '')[:70]}")
    return 0


def cmd_exposure(args) -> int:
    from core.technology_intelligence import advisories
    db = _get_db()
    if args.recompute:
        print(json.dumps(advisories.recompute_exposure(db), indent=2, default=str))
        return 0
    from core.technology_intelligence.store import TECHNOLOGY_OBSERVATIONS
    cursor = db[TECHNOLOGY_OBSERVATIONS].find(
        {"exposure.labels": {"$exists": True, "$ne": []}}).limit(args.limit)
    for obs in cursor:
        labels = ",".join(obs["exposure"]["labels"])
        print(f"{obs.get('hostname', '?'):40s} {obs['technology']:20s} "
              f"v={obs.get('version') or '?':12s} {labels}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Watch Tower technology intelligence")
    parser.add_argument("--log-level", default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="engine statistics and provider health")

    p = sub.add_parser("signatures", help="list or validate the signature database")
    p.add_argument("--validate", action="store_true")

    p = sub.add_parser("fingerprint", help="queue scope-gated fingerprinting")
    p.add_argument("--asset", help="subdomain to fingerprint (must be IN_SCOPE)")
    p.add_argument("--program", help="program id (required for --program jobs)")
    p.add_argument("--priority", type=int, default=50)
    p.add_argument("--force", action="store_true", help="ignore the refresh interval")
    p.add_argument("--run", action="store_true", help="drain the queue immediately")
    p.add_argument("--limit", type=int, default=10)

    p = sub.add_parser("jobs", help="list or drain fingerprint jobs")
    p.add_argument("--drain", action="store_true")
    p.add_argument("--limit", type=int, default=20)

    p = sub.add_parser("advisories", help="list or refresh advisory data")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--technology", action="append", default=[])
    p.add_argument("--limit", type=int, default=20)

    p = sub.add_parser("exposure", help="list or recompute exposure labels")
    p.add_argument("--recompute", action="store_true")
    p.add_argument("--limit", type=int, default=50)

    args = parser.parse_args(argv)
    logging.basicConfig(level=(args.log_level or config.LOG_LEVEL or "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.command == "fingerprint" and not args.asset and not args.program:
        parser.error("fingerprint requires --asset or --program")
    handlers = {"status": cmd_status, "signatures": cmd_signatures,
                "fingerprint": cmd_fingerprint, "jobs": cmd_jobs,
                "advisories": cmd_advisories, "exposure": cmd_exposure}
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
