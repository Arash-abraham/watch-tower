#!/usr/bin/env python3
"""Recon Automation CLI (Module 05).

  recon.py status                          engine + tools + queue overview
  recon.py tools [--check]                 tool adapter availability/versions
  recon.py list                            workflow catalog
  recon.py run KEY --source SRC --slug SLG enqueue (and run) a workflow
  recon.py process [--limit N]             claim and execute queued runs
  recon.py due                             enqueue runs due from schedules
  recon.py schedules                       list schedules
  recon.py cancel RUN_ID                   request cancellation of a run
  recon.py pause RUN_ID / resume RUN_ID
  recon.py kill [--reason TEXT]            ENGAGE the emergency kill switch
  recon.py unkill                          disengage the kill switch
  recon.py policy                          show the effective execution policy
  recon.py runs [--status S]               recent runs

Active steps only ever touch IN_SCOPE targets after immediate revalidation;
nothing here bypasses the scope gate, the policy engine or the kill switch.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from config import config
from core.recon import kill_switch, policy_engine, scheduler
from database import db

log = logging.getLogger("recon")


def _program(database, args):
    if not args.source or not args.slug:
        raise SystemExit("--source and --slug are required")
    program = database[db.PROGRAMS].find_one({"source": args.source, "slug": args.slug,
                                              "active": True})
    if not program:
        raise SystemExit("active program not found; sync it first")
    return program


def cmd_status(args) -> int:
    from core.recon.adapters import adapter_statuses
    from core.recon.store import (
        WORKFLOW_RUNS, WORKFLOW_DEFINITIONS, WORKFLOW_SCHEDULES,
    )

    database = db.get_db()
    counts = {status: database[WORKFLOW_RUNS].count_documents({"status": status})
              for status in ("QUEUED", "RUNNING", "PAUSED", "COMPLETED",
                             "COMPLETED_WITH_WARNINGS", "FAILED", "CANCELLED")}
    builtins = database[WORKFLOW_DEFINITIONS].count_documents({"builtin_key": {"$ne": None}})
    customs = database[WORKFLOW_DEFINITIONS].count_documents({"builtin_key": None})
    print(f"workflows: {builtins} built-in, {customs} custom")
    print(f"schedules: {database[WORKFLOW_SCHEDULES].count_documents({'enabled': True})} enabled")
    print("run counts: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    state = kill_switch.kill_switch_state(database)
    print(f"kill switch: {'ENGAGED' if state['kill_switch'] else 'off'}"
          + (f" (by {state.get('engaged_by')}: {state.get('reason')})" if state.get("kill_switch") else ""))
    print("tools:")
    for status in adapter_statuses():
        mark = "ok" if status["installed"] else "missing"
        version = f" {status.get('version')}" if status.get("version") else ""
        op = "active " if status.get("operation_type") == "active" else "passive"
        print(f"  [{op}] {status['tool']:<12} {mark}{version}")
    return 0


def cmd_tools(args) -> int:
    from core.recon.adapters import adapter_statuses, configured_warnings, health_check

    database = db.get_db()
    if args.check:
        statuses = health_check(database)
    else:
        statuses = adapter_statuses()
    for status in statuses:
        print(json.dumps(status, default=str))
    warnings = configured_warnings()
    if warnings:
        print("warnings:", file=sys.stderr)
        for warning in warnings:
            print(f"  - {warning}", file=sys.stderr)
    return 0


def cmd_list(args) -> int:
    from core.recon.workflow_manager import list_definitions

    database = db.get_db()
    for definition in list_definitions(database):
        builtin = " [built-in]" if definition.get("builtin_key") else ""
        state = "enabled" if definition.get("enabled") else "disabled"
        print(f"{definition.get('key'):<28} {state:<9}{builtin:<11} {definition.get('name')}")
    return 0


def cmd_run(args) -> int:
    from core.recon import workflow_manager
    from core.recon.engine import WorkflowEngine

    database = db.get_db()
    program = _program(database, args)
    try:
        run = workflow_manager.enqueue_run(
            database, args.key, program=program, owner=args.owner or "cli",
            trigger="MANUAL")
    except workflow_manager.WorkflowError as exc:
        raise SystemExit(f"cannot enqueue workflow: {exc}")
    print(f"enqueued run {run['_id']} ({run['workflow_key']}) for program "
          f"{program.get('program_name') or program.get('slug')}")
    if args.wait:
        engine = WorkflowEngine(database)
        result = engine.process_queued(limit=1)
        if result:
            run = result[0]
            print(f"run finished with status {run.get('status')}")
            if run.get("error_summary"):
                print(f"error: {run['error_summary']}")
        return 0
    return 0


def cmd_process(args) -> int:
    from core.recon.engine import WorkflowEngine

    engine = WorkflowEngine(db.get_db())
    results = engine.process_queued(limit=args.limit)
    for run in results:
        print(f"run {run.get('_id')} -> {run.get('status')}")
    print(f"processed {len(results)} run(s)")
    return 0


def cmd_due(args) -> int:
    from core.recon.engine import WorkflowEngine

    database = db.get_db()
    engine = WorkflowEngine(database)
    created = scheduler.enqueue_due(database, engine)
    print(f"enqueued {len(created)} run(s) from due schedules")
    return 0


def cmd_schedules(args) -> int:
    from core.recon.store import WORKFLOW_SCHEDULES

    database = db.get_db()
    for schedule in database[WORKFLOW_SCHEDULES].find().sort("next_run_at", 1):
        state = "enabled " if schedule.get("enabled") else "paused "
        print(f"{state} {schedule.get('schedule_type'):<8} next={schedule.get('next_run_at')} "
              f"workflow={schedule.get('workflow_key')} program={schedule.get('program_id')}")
    return 0


def cmd_cancel(args) -> int:
    from core.recon.engine import WorkflowEngine

    ok = WorkflowEngine(db.get_db()).cancel(args.run_id, actor=args.owner or "cli")
    print("cancellation requested" if ok else "run not found or already finished")
    return 0 if ok else 1


def cmd_pause(args) -> int:
    from core.recon.engine import WorkflowEngine

    ok = WorkflowEngine(db.get_db()).pause(args.run_id, actor=args.owner or "cli")
    print("pause requested" if ok else "run is not running")
    return 0 if ok else 1


def cmd_resume(args) -> int:
    from core.recon.engine import WorkflowEngine

    ok = WorkflowEngine(db.get_db()).resume(args.run_id, actor=args.owner or "cli")
    print("resumed" if ok else "run is not paused (or kill switch engaged)")
    return 0 if ok else 1


def cmd_kill(args) -> int:
    result = kill_switch.engage(db.get_db(), actor=args.owner or "cli",
                                reason=args.reason or "emergency stop")
    print(f"kill switch ENGAGED — {result['runs_cancelled']} run(s) cancelled, "
          f"{result['pids_signalled']} tool process(es) signalled")
    return 0


def cmd_unkill(args) -> int:
    kill_switch.disengage(db.get_db(), actor=args.owner or "cli")
    print("kill switch disengaged")
    return 0


def cmd_policy(args) -> int:
    print(json.dumps(policy_engine.load_policy(db.get_db()), default=str, indent=2))
    return 0


def cmd_runs(args) -> int:
    from core.recon.store import WORKFLOW_RUNS

    database = db.get_db()
    query = {"status": args.status} if args.status else {}
    for run in database[WORKFLOW_RUNS].find(query).sort("created_at", -1).limit(20):
        print(f"{run.get('_id')} {str(run.get('status')):<24} {run.get('workflow_key')} "
              f"program={run.get('program_id')} trigger={run.get('trigger')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recon Automation CLI (Module 05)")
    parser.add_argument("--log-level", default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status").set_defaults(func=cmd_status)
    tools = sub.add_parser("tools")
    tools.add_argument("--check", action="store_true", help="persist a fresh health snapshot")
    tools.set_defaults(func=cmd_tools)
    sub.add_parser("list").set_defaults(func=cmd_list)

    run = sub.add_parser("run")
    run.add_argument("key")
    run.add_argument("--source", required=True)
    run.add_argument("--slug", required=True)
    run.add_argument("--owner", default="cli")
    run.add_argument("--wait", action="store_true", help="execute immediately in this process")
    run.set_defaults(func=cmd_run)

    process = sub.add_parser("process")
    process.add_argument("--limit", type=int, default=1)
    process.set_defaults(func=cmd_process)

    sub.add_parser("due").set_defaults(func=cmd_due)
    sub.add_parser("schedules").set_defaults(func=cmd_schedules)

    cancel = sub.add_parser("cancel")
    cancel.add_argument("run_id")
    cancel.add_argument("--owner", default="cli")
    cancel.set_defaults(func=cmd_cancel)

    pause = sub.add_parser("pause")
    pause.add_argument("run_id")
    pause.add_argument("--owner", default="cli")
    pause.set_defaults(func=cmd_pause)

    resume = sub.add_parser("resume")
    resume.add_argument("run_id")
    resume.add_argument("--owner", default="cli")
    resume.set_defaults(func=cmd_resume)

    kill = sub.add_parser("kill")
    kill.add_argument("--reason", default="emergency stop")
    kill.add_argument("--owner", default="cli")
    kill.set_defaults(func=cmd_kill)

    unkill = sub.add_parser("unkill")
    unkill.add_argument("--owner", default="cli")
    unkill.set_defaults(func=cmd_unkill)

    sub.add_parser("policy").set_defaults(func=cmd_policy)

    runs = sub.add_parser("runs")
    runs.add_argument("--status", default=None)
    runs.set_defaults(func=cmd_runs)

    args = parser.parse_args(argv)
    logging.basicConfig(level=(args.log_level or "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
