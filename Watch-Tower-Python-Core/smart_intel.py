#!/usr/bin/env python3
"""Watch Tower smart intelligence CLI (Module 04).

Commands:

  status        engine statistics
  run           one full ingest + correlate + score cycle
  events        list recent canonical events (including noise/dead letters)
  incidents     list incidents by status/priority
  show          one incident with its full score explanation
  digest        print (or send) the notification digest
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from config import config  # noqa: F401 - initializes settings/env
from core.intelligence.engine import SmartIntelligenceEngine
from core.intelligence.models import PRIORITIES
from core.intelligence.recommendations import recommend
from core.intelligence.store import INTEL_EVENTS, INTEL_INCIDENTS
from core.intelligence.summaries import daily_summary, render_digest
from database.db import get_db


def _dump(data) -> None:
    print(json.dumps(data, indent=2, default=str))


def cmd_status(args) -> int:  # noqa: ARG001
    engine = SmartIntelligenceEngine(get_db())
    _dump(engine.statistics())
    return 0


def cmd_run(args) -> int:  # noqa: ARG001
    engine = SmartIntelligenceEngine(
        get_db(),
        dedup_window_hours=config.INTEL_DEDUP_WINDOW_HOURS,
        correlation_window_hours=config.INTEL_CORRELATION_WINDOW_HOURS,
        weights=config.INTEL_WEIGHTS,
    )
    _dump(engine.run_cycle())
    return 0


def cmd_events(args) -> int:
    db = get_db()
    query: dict = {}
    if args.noise:
        query["noise"] = True
    if args.dead_letters:
        query["processing_status"] = "DEAD_LETTER"
    if args.category:
        query["event_category"] = args.category
    rows = list(db[INTEL_EVENTS].find(query).sort("occurred_at", -1).limit(args.limit))
    for row in rows:
        flags = []
        if row.get("noise"):
            flags.append(f"noise:{row.get('noise_reason')}")
        if row.get("occurrences", 1) > 1:
            flags.append(f"x{row['occurrences']}")
        print(f"{row.get('occurred_at')}  {row.get('event_category') or '-':28} "
              f"{row.get('event_type'):36} {' '.join(flags)}")
    print(f"-- {len(rows)} event(s)")
    return 0


def cmd_incidents(args) -> int:
    db = get_db()
    query: dict = {}
    if args.status:
        query["status"] = args.status.upper()
    if args.priority:
        query["priority"] = args.priority.upper()
    rows = list(db[INTEL_INCIDENTS].find(query).sort("priority_score", -1).limit(args.limit))
    for row in rows:
        print(f"[{row.get('priority'):8}] {row.get('priority_score'):6}/100 "
              f"{row.get('status'):13} {row.get('title')}  ({row['_id']})")
    print(f"-- {len(rows)} incident(s)")
    return 0


def cmd_show(args) -> int:
    from bson import ObjectId
    db = get_db()
    try:
        incident = db[INTEL_INCIDENTS].find_one({"_id": ObjectId(args.id)})
    except Exception:  # noqa: BLE001
        incident = db[INTEL_INCIDENTS].find_one({"_id": args.id})
    if incident is None:
        print("incident not found", file=sys.stderr)
        return 1
    incident["recommendations"] = recommend(incident)
    _dump(incident)
    return 0


def cmd_digest(args) -> int:
    db = get_db()
    summary = daily_summary(db, hours=args.hours)
    print(render_digest(summary))
    if args.send:
        from core.intelligence.notifications import send_digest
        result = send_digest(
            db,
            min_priority=config.INTEL_NOTIFY_MIN_PRIORITY,
            max_items=config.INTEL_NOTIFY_MAX_ITEMS,
            cooldown_seconds=config.INTEL_NOTIFY_COOLDOWN_SECONDS,
        )
        _dump(result)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Watch Tower smart intelligence")
    parser.add_argument("--log-level", default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="engine statistics").set_defaults(fn=cmd_status)
    sub.add_parser("run", help="one ingest+correlate+score cycle").set_defaults(fn=cmd_run)

    p_events = sub.add_parser("events", help="list canonical events")
    p_events.add_argument("--noise", action="store_true")
    p_events.add_argument("--dead-letters", action="store_true")
    p_events.add_argument("--category", default=None)
    p_events.add_argument("--limit", type=int, default=50)
    p_events.set_defaults(fn=cmd_events)

    p_incidents = sub.add_parser("incidents", help="list incidents")
    p_incidents.add_argument("--status", default=None)
    p_incidents.add_argument("--priority", default=None,
                             choices=[p.lower() for p in PRIORITIES] + list(PRIORITIES))
    p_incidents.add_argument("--limit", type=int, default=50)
    p_incidents.set_defaults(fn=cmd_incidents)

    p_show = sub.add_parser("show", help="one incident with explanation")
    p_show.add_argument("id")
    p_show.set_defaults(fn=cmd_show)

    p_digest = sub.add_parser("digest", help="print or send the digest")
    p_digest.add_argument("--hours", type=int, default=24)
    p_digest.add_argument("--send", action="store_true")
    p_digest.set_defaults(fn=cmd_digest)

    args = parser.parse_args(argv)
    logging.basicConfig(level=(args.log_level or "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
