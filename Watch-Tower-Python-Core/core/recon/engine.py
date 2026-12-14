"""Workflow execution engine (Module 05).

Lifecycle: QUEUED -> RUNNING -> COMPLETED | COMPLETED_WITH_WARNINGS |
FAILED | CANCELLED. PAUSED is reachable from RUNNING (between steps).

Reliability properties:

* steps are dependency-ordered and checkpointed after each step;
* re-execution after interruption skips steps already completed;
* bounded retries with exponential backoff per step;
* duplicate-run prevention through idempotency keys and per-program quotas;
* cooperative cancellation (checked between targets and steps) plus
  kill-switch engagement that marks runs CANCELLED and SIGTERMs tracked
  tool subprocesses;
* the whole run is time-boxed by ``max_workflow_duration_seconds``.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta

from bson import ObjectId
from pymongo import ReturnDocument

from core.diff import utcnow
from core.recon import (
    kill_switch, policy_engine, step_executor, workflow_validator,
)
from core.recon.audit_logger import audit
from core.recon.builtin_workflows import seed_builtin_workflows
from core.recon.models import (
    AUDIT_RUN_CANCELLED, AUDIT_RUN_COMPLETED, AUDIT_RUN_FAILED,
    AUDIT_RUN_PAUSED, AUDIT_RUN_RESUMED, AUDIT_RUN_STARTED,
    RUN_CANCELLED, RUN_COMPLETED, RUN_COMPLETED_WITH_WARNINGS, RUN_FAILED,
    RUN_PAUSED, RUN_QUEUED, RUN_RUNNING, RUN_TERMINAL_STATUSES,
    STEP_CANCELLED, STEP_COMPLETED, STEP_COMPLETED_WITH_WARNINGS,
    STEP_FAILED, STEP_PENDING, STEP_RUNNING, STEP_SKIPPED,
    step_doc,
)
from core.recon.scope_gate import ScopeAuthorizationGate
from core.recon.store import (
    WORKFLOW_DEFINITIONS, WORKFLOW_RUNS, WORKFLOW_STEPS, ensure_recon_indexes,
)
from core.recon.workflow_manager import get_definition

log = logging.getLogger(__name__)


class WorkflowEngine:
    def __init__(self, db, *, policy: dict | None = None):
        self.db = db
        ensure_recon_indexes(db)
        seed_builtin_workflows(db)
        self.policy = policy or policy_engine.load_policy(db)

    # -- queue -------------------------------------------------------------
    def process_queued(self, *, limit: int = 2) -> list[dict]:
        """Claim and execute QUEUED runs (skipped entirely when the kill switch is engaged)."""
        if kill_switch.is_engaged(self.db):
            log.warning("recon kill switch engaged; queued runs are not started")
            return []
        results = []
        for _ in range(limit):
            run = self.claim_next_queued()
            if run is None:
                break
            results.append(self.execute_run(run))
        return results

    def claim_next_queued(self) -> dict | None:
        now = utcnow()
        return self.db[WORKFLOW_RUNS].find_one_and_update(
            {"status": RUN_QUEUED},
            {"$set": {"status": RUN_RUNNING, "started_at": now, "updated_at": now}},
            sort=[("created_at", 1)],
            return_document=ReturnDocument.AFTER,
        )

    # -- cancellation / pause -------------------------------------------------
    def cancel(self, run_id, *, actor: str = "system") -> bool:
        run = self.db[WORKFLOW_RUNS].find_one({"_id": _oid(run_id)})
        if not run:
            return False
        if run.get("status") in RUN_TERMINAL_STATUSES:
            return False
        self.db[WORKFLOW_RUNS].update_one(
            {"_id": run["_id"]},
            {"$set": {"cancel_requested": True, "updated_at": utcnow()}})
        kill_switch._terminate_pids(run.get("active_pids"))
        audit(self.db, AUDIT_RUN_CANCELLED, run_id=run["_id"],
              program_id=run.get("program_id"), actor=actor, decision="CANCEL_REQUESTED")
        return True

    def pause(self, run_id, *, actor: str = "system") -> bool:
        run = self.db[WORKFLOW_RUNS].find_one({"_id": _oid(run_id)})
        if not run or run.get("status") != RUN_RUNNING:
            return False
        self.db[WORKFLOW_RUNS].update_one(
            {"_id": run["_id"]}, {"$set": {"pause_requested": True, "updated_at": utcnow()}})
        audit(self.db, AUDIT_RUN_PAUSED, run_id=run["_id"],
              program_id=run.get("program_id"), actor=actor, decision="PAUSE_REQUESTED")
        return True

    def resume(self, run_id, *, actor: str = "system") -> bool:
        run = self.db[WORKFLOW_RUNS].find_one({"_id": _oid(run_id)})
        if not run or run.get("status") != RUN_PAUSED:
            return False
        if kill_switch.is_engaged(self.db):
            return False
        self.db[WORKFLOW_RUNS].update_one(
            {"_id": run["_id"]},
            {"$set": {"status": RUN_QUEUED, "pause_requested": False,
                      "started_at": None, "updated_at": utcnow()}})
        audit(self.db, AUDIT_RUN_RESUMED, run_id=run["_id"],
              program_id=run.get("program_id"), actor=actor, decision="RESUMED")
        return True

    # -- recovery -------------------------------------------------------------
    def recover_interrupted(self, *, stale_after_seconds: int | None = None) -> dict:
        """Requeue (once) or fail runs left RUNNING by an interruption."""
        stale = stale_after_seconds or int(self.policy.get("max_workflow_duration_seconds", 1800)) + 60
        cutoff = utcnow() - timedelta(seconds=stale)
        recovered = requeued = 0
        for run in self.db[WORKFLOW_RUNS].find({"status": RUN_RUNNING, "updated_at": {"$lt": cutoff}}):
            if run.get("recovery_count", 0) >= 2:
                self.db[WORKFLOW_RUNS].update_one(
                    {"_id": run["_id"]},
                    {"$set": {"status": RUN_FAILED, "finished_at": utcnow(), "updated_at": utcnow(),
                              "error_summary": "interrupted during execution (unrecoverable)"}})
                recovered += 1
            else:
                self.db[WORKFLOW_RUNS].update_one(
                    {"_id": run["_id"]},
                    {"$set": {"status": RUN_QUEUED, "started_at": None, "updated_at": utcnow()},
                     "$inc": {"recovery_count": 1}})
                requeued += 1
        return {"failed": recovered, "requeued": requeued}

    # -- execution -------------------------------------------------------------
    def execute_run(self, run: dict) -> dict:
        run_id = run["_id"]
        started_mono = time.monotonic()
        max_seconds = int(self.policy.get("max_workflow_duration_seconds", 1800))

        definition = get_definition(self.db, run.get("workflow_id"))
        if definition is None:
            return self._fail_run(run, "workflow definition no longer exists")
        program = None
        if run.get("program_id") is not None:
            program = self.db["programs"].find_one({"_id": run["program_id"]})

        gate = ScopeAuthorizationGate(self.db, program or {})
        policy = workflow_validator.merge_execution_policy(definition, self.policy)
        ctx = step_executor.RunContext(self.db, dict(run), definition, program, policy, gate)

        audit(self.db, AUDIT_RUN_STARTED, run_id=run_id, workflow_id=definition.get("_id"),
              program_id=ctx.program_id, actor=run.get("owner", "system"), decision="RUNNING")

        steps = workflow_validator.ordered_steps(definition)
        self._ensure_step_docs(run_id, steps)

        cancelled = False
        failed = False
        warnings = bool(ctx.warnings)
        total = len(steps)
        completed = 0

        for position, step in enumerate(steps, start=1):
            step_id = str(step.get("id"))
            if time.monotonic() - started_mono > max_seconds:
                self._finish_pending_steps(run_id, STEP_CANCELLED, "workflow duration exceeded")
                return self._finalize_run(ctx, run_id, RUN_FAILED, started_mono,
                                          error_summary="workflow duration exceeded")

            fresh = self.db[WORKFLOW_RUNS].find_one({"_id": run_id},
                                                    {"cancel_requested": 1, "pause_requested": 1,
                                                     "status": 1})
            if fresh and fresh.get("cancel_requested"):
                cancelled = True
                break
            if fresh and fresh.get("pause_requested"):
                self.db[WORKFLOW_RUNS].update_one(
                    {"_id": run_id},
                    {"$set": {"status": RUN_PAUSED, "updated_at": utcnow(),
                              "current_step": None}})
                # Pending steps stay PENDING and untouched; resume re-queues the run.
                return self._load_run(run_id)
            if kill_switch.is_engaged(self.db):
                cancelled = True
                self.db[WORKFLOW_RUNS].update_one(
                    {"_id": run_id}, {"$set": {"cancel_requested": True}})
                break

            existing = self.db[WORKFLOW_STEPS].find_one({"run_id": run_id, "step_id": step_id})
            if existing and existing.get("status") in (STEP_COMPLETED, STEP_COMPLETED_WITH_WARNINGS):
                completed += 1
                continue  # checkpoint: never re-run finished steps

            self._set_run(run_id, current_step=step_id, progress=(completed / total))
            ok, step_warnings = self._execute_step(ctx, step, position)
            warnings = warnings or step_warnings
            completed += 1
            self._set_run(run_id, progress=(completed / total),
                          counters=ctx, warnings=list(ctx.warnings))
            if not ok:
                failed = True
                break

        if cancelled:
            self._finish_pending_steps(run_id, STEP_CANCELLED, "cancelled")
            return self._finalize_run(ctx, run_id, RUN_CANCELLED, started_mono,
                                      error_summary="cancelled by operator or kill switch")
        if failed:
            self._finish_pending_steps(run_id, STEP_SKIPPED, "workflow aborted")
            return self._finalize_run(ctx, run_id, RUN_FAILED, started_mono,
                                      error_summary=self._last_step_error(run_id))

        final_status = RUN_COMPLETED_WITH_WARNINGS if (warnings or ctx.warnings) else RUN_COMPLETED
        return self._finalize_run(ctx, run_id, final_status, started_mono, warnings=list(ctx.warnings))

    # -- step execution -------------------------------------------------------
    def _execute_step(self, ctx: step_executor.RunContext, step: dict, position: int):
        run_id = ctx.run_id
        step_id = str(step.get("id"))
        step_type = str(step.get("type"))
        handler = step_executor.STEP_HANDLERS.get(step_type)
        optional = bool(step.get("optional"))
        now = utcnow()

        self.db[WORKFLOW_STEPS].update_one(
            {"run_id": run_id, "step_id": step_id},
            {"$set": {"status": STEP_RUNNING, "started_at": now,
                      "input_summary": {"type": step_type,
                                        "candidates": len(ctx.candidates),
                                        "config_keys": sorted((step.get("config") or {}))}}})

        retry = (step.get("retry") or {})
        max_attempts = 1 + int(retry.get("max_attempts", 0))
        backoff = float(retry.get("backoff_seconds", 1.0))
        error = None
        for attempt in range(1, max_attempts + 1):
            try:
                result = handler(ctx, step)
                self.db[WORKFLOW_STEPS].update_one(
                    {"run_id": run_id, "step_id": step_id},
                    {"$set": {"status": STEP_COMPLETED, "finished_at": utcnow(),
                              "output_summary": _cap_summary(result),
                              "retry_count": attempt - 1,
                              "error": None,
                              "duration_ms": _duration_ms(self.db, run_id, step_id)}})
                return True, bool(ctx.warnings)
            except Exception as exc:  # noqa: BLE001 - per-step fault isolation
                error = exc
                self.db[WORKFLOW_STEPS].update_one(
                    {"run_id": run_id, "step_id": step_id},
                    {"$set": {"retry_count": attempt}})
                if attempt < max_attempts:
                    time.sleep(min(backoff * (2 ** (attempt - 1)), 30))

        message = f"{type(error).__name__}: {error}"[:400]
        self.db[WORKFLOW_STEPS].update_one(
            {"run_id": run_id, "step_id": step_id},
            {"$set": {"status": STEP_FAILED, "finished_at": utcnow(), "error": message,
                      "duration_ms": _duration_ms(self.db, run_id, step_id)}})
        log.error("step %s of run %s failed: %s", step_id, run_id, message)
        if optional:
            ctx.warn(f"optional step {step_id} failed: {message}")
            self.db[WORKFLOW_STEPS].update_one(
                {"run_id": run_id, "step_id": step_id},
                {"$set": {"status": STEP_COMPLETED_WITH_WARNINGS}})
            return True, True
        ctx.warnings.append(f"step {step_id} failed: {message}")
        return False, True

    # -- helpers -----------------------------------------------------------
    def _ensure_step_docs(self, run_id, steps) -> None:
        for index, step in enumerate(steps):
            self.db[WORKFLOW_STEPS].update_one(
                {"run_id": run_id, "step_id": str(step.get("id"))},
                {"$setOnInsert": step_doc(run_id=run_id, step_id=str(step.get("id")),
                                          step_type=str(step.get("type")),
                                          name=str(step.get("name") or step.get("id")),
                                          index=index, depends_on=step.get("depends_on"))},
                upsert=True)

    def _finish_pending_steps(self, run_id, status, reason) -> None:
        self.db[WORKFLOW_STEPS].update_many(
            {"run_id": run_id, "status": {"$in": [STEP_PENDING, STEP_RUNNING]}},
            {"$set": {"status": status, "finished_at": utcnow(),
                      **({"error": reason} if reason else {})}})

    def _set_run(self, run_id, *, current_step=None, progress=None,
                 counters=None, warnings=None) -> None:
        update: dict = {"updated_at": utcnow()}
        if current_step is not None:
            update["current_step"] = current_step
        if progress is not None:
            update["progress"] = round(min(1.0, max(0.0, progress)), 4)
        if warnings is not None:
            update["warnings"] = warnings[:50]
        if counters is not None:
            update["target_count"] = counters.targets_attempted
            update["succeeded_targets"] = counters.targets_succeeded
            update["failed_targets"] = counters.targets_failed
            update["discovered_assets"] = len(counters.new_assets)
        self.db[WORKFLOW_RUNS].update_one({"_id": run_id}, {"$set": update})

    def _finalize_run(self, ctx, run_id, status, started_mono, *,
                      error_summary=None, warnings=None) -> dict:
        now = utcnow()
        duration = time.monotonic() - started_mono
        context = {"services": len(ctx.services), "endpoints": len(ctx.endpoints),
                   "findings": len(ctx.safe_findings), "new_assets": len(ctx.new_assets)}
        update = {
            "status": status,
            "finished_at": now,
            "updated_at": now,
            "current_step": None,
            "progress": 1.0,
            "error_summary": (error_summary or "")[:400] or None,
            "warnings": (warnings or list(ctx.warnings))[:50],
            "errors": [e for e in [error_summary] if e],
            "notification_context": context,
            "counters": context,
            "active_pids": [],
            "duration_seconds": round(duration, 3),
        }
        update["target_count"] = ctx.targets_attempted
        update["succeeded_targets"] = ctx.targets_succeeded
        update["failed_targets"] = ctx.targets_failed
        update["discovered_assets"] = len(ctx.new_assets)
        self.db[WORKFLOW_RUNS].update_one({"_id": run_id}, {"$set": update})
        audit(self.db,
              AUDIT_RUN_COMPLETED if status in (RUN_COMPLETED, RUN_COMPLETED_WITH_WARNINGS)
              else (AUDIT_RUN_CANCELLED if status == RUN_CANCELLED else AUDIT_RUN_FAILED),
              run_id=run_id, workflow_id=ctx.definition.get("_id"),
              program_id=ctx.program_id, actor=ctx.run.get("owner", "system"),
              decision=status, details=context)
        return self._load_run(run_id)

    def _fail_run(self, run, reason) -> dict:
        now = utcnow()
        self.db[WORKFLOW_RUNS].update_one(
            {"_id": run["_id"]},
            {"$set": {"status": RUN_FAILED, "finished_at": now, "updated_at": now,
                      "error_summary": reason[:400], "current_step": None}})
        audit(self.db, AUDIT_RUN_FAILED, run_id=run["_id"],
              program_id=run.get("program_id"), actor=run.get("owner", "system"),
              decision="FAILED", details={"reason": reason})
        return self._load_run(run["_id"])

    def _last_step_error(self, run_id) -> str:
        step = self.db[WORKFLOW_STEPS].find_one(
            {"run_id": run_id, "status": STEP_FAILED}, sort=[("index", -1)])
        return (step or {}).get("error") or "step execution failed"

    def _load_run(self, run_id) -> dict:
        return self.db[WORKFLOW_RUNS].find_one({"_id": run_id}) or {}


def _oid(value):
    return value if isinstance(value, ObjectId) else ObjectId(str(value))


def _duration_ms(db, run_id, step_id) -> int | None:
    step = db[WORKFLOW_STEPS].find_one({"run_id": run_id, "step_id": step_id},
                                       {"started_at": 1})
    started = (step or {}).get("started_at")
    if not isinstance(started, datetime):
        return None
    return int((utcnow() - started).total_seconds() * 1000)


def _cap_summary(result) -> dict:
    summary = {}
    for key, value in (result or {}).items():
        if isinstance(value, (str, int, float, bool)) or value is None:
            summary[key] = value
        elif isinstance(value, dict):
            summary[key] = {str(k): v for k, v in list(value.items())[:20]}
        elif isinstance(value, list):
            summary[key] = {"count": len(value)}
    return summary
