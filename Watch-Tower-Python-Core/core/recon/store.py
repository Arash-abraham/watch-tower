"""MongoDB collections and indexes for the Recon Automation Engine.

All collections are additive; nothing existing is modified.

``workflow_definitions``  versioned workflow definitions (built-ins seeded)
``workflow_runs``         execution-level state (queue, progress, counters)
``workflow_steps``        per-step execution records
``workflow_artifacts``    capped inline/evidence records per step
``recon_tool_registry``   adapter availability/version/health snapshots
``execution_policies``    execution & safety policy documents
``workflow_schedules``    recurring schedules (hourly/daily/weekly/cron)
``execution_audit_logs``  authorization decisions and administrative actions
``recon_control``         global kill switch + notification state
"""

from __future__ import annotations

import logging

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

log = logging.getLogger(__name__)

WORKFLOW_DEFINITIONS = "workflow_definitions"
WORKFLOW_RUNS = "workflow_runs"
WORKFLOW_STEPS = "workflow_steps"
WORKFLOW_ARTIFACTS = "workflow_artifacts"
RECON_TOOL_REGISTRY = "recon_tool_registry"
EXECUTION_POLICIES = "execution_policies"
WORKFLOW_SCHEDULES = "workflow_schedules"
EXECUTION_AUDIT_LOGS = "execution_audit_logs"
RECON_CONTROL = "recon_control"

COLLECTIONS = (
    WORKFLOW_DEFINITIONS, WORKFLOW_RUNS, WORKFLOW_STEPS, WORKFLOW_ARTIFACTS,
    RECON_TOOL_REGISTRY, EXECUTION_POLICIES, WORKFLOW_SCHEDULES,
    EXECUTION_AUDIT_LOGS, RECON_CONTROL,
)

CONTROL_GLOBAL = "global"
CONTROL_NOTIFY_STATE = "notification_state"


def ensure_recon_indexes(db) -> None:
    """Create additive indexes. Safe to run repeatedly (mongomock compatible)."""
    try:
        wd = db[WORKFLOW_DEFINITIONS]
        wd.create_index([("key", ASCENDING), ("version", ASCENDING)], unique=True)
        wd.create_index([("builtin_key", ASCENDING)])
        wd.create_index([("enabled", ASCENDING), ("trigger", ASCENDING)])

        wr = db[WORKFLOW_RUNS]
        wr.create_index([("workflow_id", ASCENDING), ("created_at", DESCENDING)])
        wr.create_index([("program_id", ASCENDING), ("created_at", DESCENDING)])
        wr.create_index([("status", ASCENDING), ("created_at", DESCENDING)])
        wr.create_index([("idempotency_key", ASCENDING)],
                        unique=True, partialFilterExpression={"idempotency_key": {"$type": "string"}})
        wr.create_index([("trigger", ASCENDING), ("status", ASCENDING)])

        ws = db[WORKFLOW_STEPS]
        ws.create_index([("run_id", ASCENDING), ("index", ASCENDING)], unique=True)
        ws.create_index([("run_id", ASCENDING), ("step_id", ASCENDING)])
        ws.create_index([("status", ASCENDING)])

        wa = db[WORKFLOW_ARTIFACTS]
        wa.create_index([("run_id", ASCENDING), ("artifact_type", ASCENDING)])
        wa.create_index([("program_id", ASCENDING), ("created_at", DESCENDING)])
        wa.create_index([("artifact_type", ASCENDING), ("created_at", DESCENDING)])
        wa.create_index([("asset_id", ASCENDING), ("created_at", DESCENDING)])

        db[RECON_TOOL_REGISTRY].create_index([("tool", ASCENDING)], unique=True)

        db[EXECUTION_POLICIES].create_index([("policy_id", ASCENDING)], unique=True)

        sc = db[WORKFLOW_SCHEDULES]
        sc.create_index([("enabled", ASCENDING), ("next_run_at", ASCENDING)])
        sc.create_index([("workflow_id", ASCENDING), ("program_id", ASCENDING)], unique=True)

        al = db[EXECUTION_AUDIT_LOGS]
        al.create_index([("timestamp", DESCENDING)])
        al.create_index([("program_id", ASCENDING), ("timestamp", DESCENDING)])
        al.create_index([("run_id", ASCENDING), ("timestamp", DESCENDING)])
        al.create_index([("action", ASCENDING), ("timestamp", DESCENDING)])
    except PyMongoError:  # pragma: no cover - best effort, like Modules 01-04
        log.exception("failed to ensure recon indexes")
