#!/usr/bin/env python3
"""Program Intelligence CLI (Module 06).

  program_intel.py sync [--program ID] [--no-recommendations]
  program_intel.py summary
  program_intel.py recommendations [--program ID] [--category CAT]
                                   [--status ST] [--limit N] [--offset N]
  program_intel.py accept|dismiss <id> [--actor A] [--note N]
  program_intel.py convert <id> [--actor A]
  program_intel.py priority --program ID | --asset ID
  program_intel.py compare --programs ID1 ID2 [ID3 ...]
  program_intel.py plans [--program ID] [--status ST]
  program_intel.py plan-create --program ID --objective "..." [--asset ID] ...
  program_intel.py plan-status --plan ID --status ST [--note N]
  program_intel.py timeline --program ID [--source SRC] [--limit N] [--offset N]
  program_intel.py advisories [--source S] [--product P] [--kev] [--limit N]
  program_intel.py advisory-sync [--source cisa-kev|nvd]
  program_intel.py weights                     show current scoring weights
  program_intel.py weights-set --factor F --value V --actor A

Reads stored collector/asset/technology data; never fetches targets.
"""

import argparse
import json
import logging
import sys

from config import config
from database import db

log = logging.getLogger("program_intel")


def _dump(doc) -> str:
    return json.dumps(doc, indent=2, default=str, ensure_ascii=False)


def _program_id(args) -> str:
    raw = args.program
    doc = db.get_db()[db.PROGRAMS].find_one({"_id": raw}) if raw else None
    if doc is None and raw:
        # allow source/slug addressing: "hackerone/acme"
        if "/" in raw:
            source, slug = raw.split("/", 1)
            doc = db.get_db()[db.PROGRAMS].find_one({"source": source, "slug": slug})
    if doc is None:
        raise SystemExit(f"program not found: {raw} (sync the collector first)")
    return doc["_id"]


def cmd_sync(args) -> int:
    from core.program_intelligence import engine

    database = db.get_db()
    if args.program:
        result = engine.sync_program(database, _program_id(args),
                                     include_recommendations=not args.no_recommendations)
        print(_dump(result))
    else:
        print(_dump(engine.sync_all(database, limit=args.limit,
                                    include_recommendations=not args.no_recommendations)))
    return 0


def cmd_summary(args) -> int:
    from core.program_intelligence import engine

    print(_dump(engine.dashboard_summary(db.get_db())))
    return 0


def cmd_recommendations(args) -> int:
    from core.program_intelligence.opportunity_engine import list_recommendations

    program_id = _program_id(args) if args.program else None
    print(_dump(list_recommendations(db.get_db(), program_id=program_id,
                                     category=args.category, status=args.status,
                                     limit=args.limit, offset=args.offset)))
    return 0


def cmd_recommendation_transition(args) -> int:
    from core.program_intelligence.recommendations.lifecycle import transition, TransitionError

    target = {"accept": "ACCEPTED", "dismiss": "DISMISSED", "reopen": "OPEN"}[args.command]
    try:
        updated = transition(db.get_db(), args.id, target, actor=args.actor, note=args.note)
    except (TransitionError, KeyError) as exc:
        raise SystemExit(str(exc)) from exc
    print(_dump(updated))
    return 0


def cmd_convert(args) -> int:
    from core.program_intelligence.strategy_planner import convert_recommendation_to_plan, PlanValidationError

    try:
        plan = convert_recommendation_to_plan(db.get_db(), args.id, actor=args.actor)
    except (PlanValidationError, KeyError) as exc:
        raise SystemExit(str(exc)) from exc
    print(_dump(plan))
    return 0


def cmd_priority(args) -> int:
    from core.program_intelligence.priority_scorer import latest_asset_score, latest_program_score

    if args.asset:
        print(_dump(latest_asset_score(db.get_db(), args.asset)))
    else:
        print(_dump(latest_program_score(db.get_db(), _program_id(args))))
    return 0


def cmd_compare(args) -> int:
    from core.program_intelligence.comparison_engine import compare_programs

    ids = [_program_id(argparse.Namespace(program=p)) for p in args.programs]
    print(_dump(compare_programs(db.get_db(), ids, persist=args.persist, actor=args.actor)))
    return 0


def cmd_plans(args) -> int:
    from core.program_intelligence import strategy_planner

    program_id = _program_id(args) if args.program else None
    print(_dump(strategy_planner.list_plans(db.get_db(), program_id=program_id, status=args.status,
                                            limit=args.limit, offset=args.offset)))
    return 0


def cmd_plan_create(args) -> int:
    from core.program_intelligence import strategy_planner

    program_id = _program_id(args)
    plan = strategy_planner.create_plan(db.get_db(), {
        "program_id": program_id,
        "objective": args.objective,
        "title": args.title,
        "asset_ids": args.asset or [],
        "suggested_workflows": args.workflow or [],
        "manual_review_areas": args.manual_review or [],
        "priority_score": args.priority_score,
        "confidence": args.confidence,
    }, actor=args.actor)
    print(_dump(plan))
    return 0


def cmd_plan_status(args) -> int:
    from core.program_intelligence import strategy_planner

    try:
        plan = strategy_planner.set_plan_status(db.get_db(), args.plan, args.status,
                                                actor=args.actor, note=args.note)
    except (strategy_planner.PlanValidationError, KeyError) as exc:
        raise SystemExit(str(exc)) from exc
    print(_dump(plan))
    return 0


def cmd_timeline(args) -> int:
    from core.program_intelligence.timeline_manager import program_timeline

    print(_dump(program_timeline(db.get_db(), _program_id(args), source=args.source,
                                 limit=args.limit, offset=args.offset)))
    return 0


def cmd_advisories(args) -> int:
    from core.program_intelligence.advisory_service import list_advisories

    print(_dump(list_advisories(db.get_db(), source=args.source, product=args.product,
                                cve_id=args.cve, kev_only=args.kev,
                                limit=args.limit, offset=args.offset)))
    return 0


def cmd_advisory_sync(args) -> int:
    from core.program_intelligence import advisory_service

    database = db.get_db()
    if args.source in (None, "cisa-kev"):
        print(_dump(advisory_service.sync_cisa_kev(database)))
    if args.source in (None, "nvd"):
        print(_dump(advisory_service.sync_nvd_recent(database)))
    return 0


def cmd_weights(args) -> int:
    from core.program_intelligence.scoring.weights import load_weights

    print(_dump(load_weights(db.get_db())))
    return 0


def cmd_weights_set(args) -> int:
    from core.program_intelligence.scoring.weights import save_weights

    doc = save_weights(db.get_db(), {args.factor: args.value}, actor=args.actor,
                       now=__import__("core.diff", fromlist=["utcnow"]).utcnow())
    print(_dump(doc))
    return 0


def main(argv=None) -> int:
    logging.basicConfig(level=getattr(logging, str(config.LOG_LEVEL or "INFO").upper(), logging.INFO),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Watch Tower Program Intelligence (Module 06)")
    sub = parser.add_subparsers(dest="command", required=True)

    sync = sub.add_parser("sync", help="sync profiles/opportunities for stored programs")
    sync.add_argument("--program", default=None, help="_id or source/slug (default: all)")
    sync.add_argument("--limit", type=int, default=None)
    sync.add_argument("--no-recommendations", action="store_true")
    sync.set_defaults(func=cmd_sync)

    summary = sub.add_parser("summary", help="dashboard KPIs")
    summary.set_defaults(func=cmd_summary)

    recs = sub.add_parser("recommendations", help="list recommendations")
    recs.add_argument("--program", default=None)
    recs.add_argument("--category", default=None)
    recs.add_argument("--status", default=None)
    recs.add_argument("--limit", type=int, default=50)
    recs.add_argument("--offset", type=int, default=0)
    recs.set_defaults(func=cmd_recommendations)

    for command, helptext in (("accept", "accept a recommendation"),
                              ("dismiss", "dismiss a recommendation"),
                              ("reopen", "re-open a dismissed/expired recommendation")):
        transition = sub.add_parser(command, help=helptext)
        transition.add_argument("id")
        transition.add_argument("--actor", default="cli")
        transition.add_argument("--note", default=None)
        transition.set_defaults(func=cmd_recommendation_transition)

    convert = sub.add_parser("convert", help="convert a recommendation to a research plan")
    convert.add_argument("id")
    convert.add_argument("--actor", default="cli")
    convert.set_defaults(func=cmd_convert)

    priority = sub.add_parser("priority", help="show latest priority score")
    priority.add_argument("--program", default=None)
    priority.add_argument("--asset", default=None)
    priority.set_defaults(func=cmd_priority)

    compare = sub.add_parser("compare", help="compare 2-5 programs (stored facts only)")
    compare.add_argument("--programs", nargs="+", required=True)
    compare.add_argument("--persist", action="store_true")
    compare.add_argument("--actor", default="cli")
    compare.set_defaults(func=cmd_compare)

    plans = sub.add_parser("plans", help="list research plans")
    plans.add_argument("--program", default=None)
    plans.add_argument("--status", default=None)
    plans.add_argument("--limit", type=int, default=50)
    plans.add_argument("--offset", type=int, default=0)
    plans.set_defaults(func=cmd_plans)

    plan_create = sub.add_parser("plan-create", help="create a research plan")
    plan_create.add_argument("--program", required=True)
    plan_create.add_argument("--objective", required=True)
    plan_create.add_argument("--title", default=None)
    plan_create.add_argument("--asset", action="append", default=[])
    plan_create.add_argument("--workflow", action="append", default=[])
    plan_create.add_argument("--manual-review", action="append", default=[])
    plan_create.add_argument("--priority-score", type=float, default=0.0)
    plan_create.add_argument("--confidence", type=float, default=0.5)
    plan_create.add_argument("--actor", default="cli")
    plan_create.set_defaults(func=cmd_plan_create)

    plan_status = sub.add_parser("plan-status", help="transition a plan's status")
    plan_status.add_argument("--plan", required=True)
    plan_status.add_argument("--status", required=True)
    plan_status.add_argument("--note", default=None)
    plan_status.add_argument("--actor", default="cli")
    plan_status.set_defaults(func=cmd_plan_status)

    timeline = sub.add_parser("timeline", help="unified program timeline")
    timeline.add_argument("--program", required=True)
    timeline.add_argument("--source", default=None)
    timeline.add_argument("--limit", type=int, default=50)
    timeline.add_argument("--offset", type=int, default=0)
    timeline.set_defaults(func=cmd_timeline)

    advisories = sub.add_parser("advisories", help="list stored advisories")
    advisories.add_argument("--source", default=None)
    advisories.add_argument("--product", default=None)
    advisories.add_argument("--cve", default=None)
    advisories.add_argument("--kev", action="store_true")
    advisories.add_argument("--limit", type=int, default=50)
    advisories.add_argument("--offset", type=int, default=0)
    advisories.set_defaults(func=cmd_advisories)

    advisory_sync = sub.add_parser("advisory-sync", help="sync advisory feeds (explicit network)")
    advisory_sync.add_argument("--source", default=None, choices=["cisa-kev", "nvd"])
    advisory_sync.set_defaults(func=cmd_advisory_sync)

    weights = sub.add_parser("weights", help="show scoring weights")
    weights.set_defaults(func=cmd_weights)

    weights_set = sub.add_parser("weights-set", help="set one scoring weight (audited)")
    weights_set.add_argument("--factor", required=True)
    weights_set.add_argument("--value", type=float, required=True)
    weights_set.add_argument("--actor", required=True)
    weights_set.set_defaults(func=cmd_weights_set)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
