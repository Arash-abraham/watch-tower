#!/usr/bin/env python3
"""Scope & Change Intelligence CLI (Module 02).

  scope_intel.py sync [-s SRC] [-p SLUG]        snapshot/diff stored programs
  scope_intel.py versions -s SRC -p SLUG        list scope versions
  scope_intel.py show -s SRC -p SLUG [-v N]     show one snapshot's rules
  scope_intel.py compare -s SRC -p SLUG -a 1 -b 2   diff two versions
  scope_intel.py evaluate -s SRC -p SLUG TARGET [--type TYPE]
  scope_intel.py events [--priority P] [--limit N]  recent change events
  scope_intel.py conflicts                      unresolved rule conflicts
  scope_intel.py impact -s SRC -p SLUG          latest impact report
  scope_intel.py jobs [--limit N]               collection job health
  scope_intel.py override -s SRC -p SLUG TARGET --type TYPE --status ST --actor A --reason R
  scope_intel.py notify [--force]               flush the scope event digest

Reads program documents exactly as the collector stores them; never
fetches the network itself (run ``monitor.py`` first).
"""

import argparse
import json
import logging
import sys

from config import config
from core.scope_intelligence import impact as impact_mod
from core.scope_intelligence.differ import diff_snapshots
from core.scope_intelligence.engine import ScopeIntelligenceEngine
from core.scope_intelligence.evaluator import ScopeEvaluator
from core.scope_intelligence.notifications import flush_notifications
from core.scope_intelligence.store import (
    SCOPE_CHANGE_EVENTS,
    SCOPE_COLLECTION_JOBS,
    SCOPE_CONFLICTS,
    SCOPE_IMPACT_REPORTS,
)
from database import db

log = logging.getLogger("scope_intel")


def _engine(database) -> ScopeIntelligenceEngine:
    return ScopeIntelligenceEngine(
        database, async_impact_threshold=config.SCOPE_ASYNC_IMPACT_THRESHOLD or 2000)


def _load_program(database, source: str, slug: str) -> dict:
    program = database[db.PROGRAMS].find_one({"source": source, "slug": slug})
    if not program:
        raise SystemExit(f"program not found: {source}/{slug} (sync it first)")
    return program


def _dump(doc) -> str:
    return json.dumps(doc, indent=2, default=str, ensure_ascii=False)


def cmd_sync(args) -> int:
    database = db.get_db()
    engine = _engine(database)
    query = {}
    if args.source:
        query["source"] = args.source
    if args.program:
        query["slug"] = args.program
    processed = versions = events = 0
    for program in database[db.PROGRAMS].find(query):
        summary = engine.process_program(program)
        processed += 1
        if summary.get("created_version"):
            versions += 1
            print(f"{program['source']}/{program['slug']}: version {summary['created_version']} "
                  f"({summary['events']} event(s), {summary['conflicts']} conflict(s), "
                  f"{summary['reclassified']} asset(s) reclassified)")
        events += summary.get("events", 0)
    impact_mod.run_queued_impacts(database, engine.snapshots, differ=diff_snapshots)
    print(f"done: {processed} program(s), {versions} new version(s), {events} event(s)")
    return 0


def cmd_versions(args) -> int:
    database = db.get_db()
    program = _load_program(database, args.source, args.program)
    engine = _engine(database)
    rows = engine.snapshots.versions(program["_id"], limit=args.limit)
    if not rows:
        print("no snapshots yet — run `scope_intel.py sync` first")
        return 0
    for row in rows:
        print(f"v{row['version_number']:<4} {row.get('collected_at')}  "
              f"{row.get('rule_count', '?')} rule(s)  hash={row.get('normalized_scope_hash', '')[:16]}")
    return 0


def cmd_show(args) -> int:
    database = db.get_db()
    program = _load_program(database, args.source, args.program)
    engine = _engine(database)
    snapshot = (engine.snapshots.get_version(program["_id"], args.version)
                if args.version else engine.snapshots.latest(program["_id"]))
    if snapshot is None:
        print("snapshot not found")
        return 1
    print(f"{program['source']}/{program['slug']} — version {snapshot['version_number']}")
    for rule in snapshot.get("normalized_scope") or []:
        flag = "" if rule.get("valid", True) else "  [INVALID]"
        print(f"  {rule['inclusion']:<8} {rule['rule_type']:<24} {rule.get('normalized_value') or rule['value']}{flag}")
    return 0


def cmd_compare(args) -> int:
    database = db.get_db()
    program = _load_program(database, args.source, args.program)
    engine = _engine(database)
    old = engine.snapshots.get_version(program["_id"], args.version_a)
    new = engine.snapshots.get_version(program["_id"], args.version_b)
    if old is None or new is None:
        print("one or both versions not found")
        return 1
    diff = diff_snapshots(old, new)
    print(f"v{args.version_a} -> v{args.version_b}: "
          f"+{len(diff['added'])} added, -{len(diff['removed'])} removed, "
          f"~{len(diff['modified'])} modified, {len(diff['semantic_changes'])} semantic, "
          f"{len(diff['unchanged'])} unchanged")
    for rule in diff["added"]:
        print(f"  + {rule['inclusion']:<8} {rule['value']}")
    for rule in diff["removed"]:
        print(f"  - {rule['inclusion']:<8} {rule['value']}")
    for mod in diff["modified"]:
        print(f"  ~ {mod['rule']['value']}  changed: {', '.join(mod['changes'])} ({mod['impact']})")
    for sem in diff["semantic_changes"]:
        print(f"  * {sem['kind']}: {sem['note']} ({sem['impact']})")
    return 0


def cmd_evaluate(args) -> int:
    database = db.get_db()
    program = _load_program(database, args.source, args.program)
    engine = _engine(database)
    snapshot = engine.snapshots.latest(program["_id"])
    if snapshot is None:
        print("no snapshot for this program — run `scope_intel.py sync` first")
        return 1
    evaluator = ScopeEvaluator.from_snapshot(snapshot)
    result = evaluator.evaluate(args.target, args.type)
    print(_dump({k: result[k] for k in ("asset", "asset_type", "scope_status", "reason",
                                        "matching_rule", "excluding_rule", "scope_version")}))
    return 0


def cmd_events(args) -> int:
    database = db.get_db()
    query = {}
    if args.priority:
        query["priority"] = args.priority.upper()
    rows = list(database[SCOPE_CHANGE_EVENTS].find(query).sort("detected_at", -1).limit(args.limit))
    for row in rows:
        program = row.get("program_name") or row.get("slug") or row.get("source") or "-"
        print(f"{row.get('detected_at')}  [{row.get('priority'):<8}] {row.get('event_type'):<28} "
              f"{program}  score={row.get('priority_score')}")
    if not rows:
        print("no events")
    return 0


def cmd_conflicts(args) -> int:
    database = db.get_db()
    rows = list(database[SCOPE_CONFLICTS].find({"resolved": False}).sort("last_seen", -1).limit(args.limit))
    for row in rows:
        print(f"{row.get('source')}/{row.get('slug')}  {row.get('value')}  "
              f"(since v{row.get('first_version')})")
    if not rows:
        print("no unresolved conflicts")
    return 0


def cmd_impact(args) -> int:
    database = db.get_db()
    program = _load_program(database, args.source, args.program)
    report = database[SCOPE_IMPACT_REPORTS].find_one(
        {"program_id": program["_id"]}, sort=[("new_version", -1)])
    if report is None:
        print("no impact report for this program")
        return 1
    print(_dump({k: report.get(k) for k in ("old_version", "new_version", "status", "counts", "computed_at")}))
    return 0


def cmd_jobs(args) -> int:
    database = db.get_db()
    rows = list(database[SCOPE_COLLECTION_JOBS].find().sort("finished_at", -1).limit(args.limit))
    for row in rows:
        target = row.get("slug") or row.get("source") or "-"
        error = f"  error: {row.get('error')}" if row.get("error") else ""
        print(f"{row.get('finished_at')}  {row.get('status'):<10} {row.get('scope'):<8} {target}{error}")
    if not rows:
        print("no collection jobs recorded")
    return 0


def cmd_override(args) -> int:
    database = db.get_db()
    program = _load_program(database, args.source, args.program)
    engine = _engine(database)
    result = engine.apply_manual_override(
        program, args.target, args.type, args.status,
        actor=args.actor, reason=args.reason)
    print(f"{result['asset']}: {result['old_status']} -> {result['new_status']} (audited)")
    return 0


def cmd_notify(args) -> int:
    database = db.get_db()
    result = flush_notifications(database, force=args.force)
    if result.get("skipped"):
        print(f"skipped: {result['skipped']}")
    else:
        print(f"sent {result['events']} event(s) to {result['sent']} channel(s)")
    return 0


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Watch Tower scope intelligence")
    sub = parser.add_subparsers(dest="command", required=True)

    sync = sub.add_parser("sync", help="snapshot/diff the stored programs")
    sync.add_argument("-s", "--source", default=None)
    sync.add_argument("-p", "--program", default=None)
    sync.set_defaults(func=cmd_sync)

    versions = sub.add_parser("versions", help="list scope versions of a program")
    versions.add_argument("-s", "--source", required=True)
    versions.add_argument("-p", "--program", required=True)
    versions.add_argument("--limit", type=int, default=50)
    versions.set_defaults(func=cmd_versions)

    show = sub.add_parser("show", help="show one snapshot's normalized rules")
    show.add_argument("-s", "--source", required=True)
    show.add_argument("-p", "--program", required=True)
    show.add_argument("-v", "--version", type=int, default=None)
    show.set_defaults(func=cmd_show)

    compare = sub.add_parser("compare", help="diff two scope versions")
    compare.add_argument("-s", "--source", required=True)
    compare.add_argument("-p", "--program", required=True)
    compare.add_argument("-a", "--version-a", type=int, required=True)
    compare.add_argument("-b", "--version-b", type=int, required=True)
    compare.set_defaults(func=cmd_compare)

    evaluate = sub.add_parser("evaluate", help="evaluate one asset against the latest scope")
    evaluate.add_argument("-s", "--source", required=True)
    evaluate.add_argument("-p", "--program", required=True)
    evaluate.add_argument("target")
    evaluate.add_argument("--type", default="SUBDOMAIN",
                          choices=["DOMAIN", "SUBDOMAIN", "HOSTNAME", "IP", "URL"])
    evaluate.set_defaults(func=cmd_evaluate)

    events = sub.add_parser("events", help="recent scope change events")
    events.add_argument("--priority", default=None)
    events.add_argument("--limit", type=int, default=30)
    events.set_defaults(func=cmd_events)

    conflicts = sub.add_parser("conflicts", help="unresolved rule conflicts")
    conflicts.add_argument("--limit", type=int, default=50)
    conflicts.set_defaults(func=cmd_conflicts)

    impact = sub.add_parser("impact", help="latest impact report of a program")
    impact.add_argument("-s", "--source", required=True)
    impact.add_argument("-p", "--program", required=True)
    impact.set_defaults(func=cmd_impact)

    jobs = sub.add_parser("jobs", help="collection job health")
    jobs.add_argument("--limit", type=int, default=30)
    jobs.set_defaults(func=cmd_jobs)

    override = sub.add_parser("override", help="manually override an asset's scope status (audited)")
    override.add_argument("-s", "--source", required=True)
    override.add_argument("-p", "--program", required=True)
    override.add_argument("target")
    override.add_argument("--type", required=True,
                          choices=["DOMAIN", "SUBDOMAIN", "HOSTNAME", "IP", "URL"])
    override.add_argument("--status", required=True,
                          choices=["IN_SCOPE", "OUT_OF_SCOPE", "UNKNOWN", "CONFLICT", "PENDING_REVIEW"])
    override.add_argument("--actor", required=True)
    override.add_argument("--reason", required=True)
    override.set_defaults(func=cmd_override)

    notify = sub.add_parser("notify", help="send the pending scope event digest")
    notify.add_argument("--force", action="store_true", help="ignore the cooldown")
    notify.set_defaults(func=cmd_notify)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
