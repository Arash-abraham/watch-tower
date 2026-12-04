"""Emergency stop controller.

Engaging the kill switch (``recon_control`` document ``_id="global"``,
``kill_switch=True``):

* prevents new runs from being created or claimed,
* marks queued/running runs as CANCELLED,
* sends SIGTERM to tool subprocesses whose PIDs are tracked on those runs
  (best effort, immediate).

It is global and deliberately simple: one flag, one action, no tuning.
"""

from __future__ import annotations

import logging
import os
import signal

from core.diff import utcnow
from core.recon.models import (
    AUDIT_KILL_SWITCH, RUN_CANCELLED, RUN_QUEUED, RUN_RUNNING, RUN_PENDING,
)
from core.recon.store import RECON_CONTROL, CONTROL_GLOBAL
from core.recon.audit_logger import audit

log = logging.getLogger(__name__)


def is_engaged(db) -> bool:
    try:
        doc = db[RECON_CONTROL].find_one({"_id": CONTROL_GLOBAL}) or {}
        return bool(doc.get("kill_switch"))
    except Exception:  # noqa: BLE001 - fail closed: treat errors as engaged
        log.exception("kill switch state unreadable; failing closed")
        return True


def kill_switch_state(db) -> dict:
    doc = db[RECON_CONTROL].find_one({"_id": CONTROL_GLOBAL}) or {}
    return {
        "kill_switch": bool(doc.get("kill_switch")),
        "engaged_at": doc.get("engaged_at"),
        "engaged_by": doc.get("engaged_by"),
        "reason": doc.get("reason"),
    }


def _terminate_pids(pids) -> int:
    sent = 0
    for pid in pids or []:
        try:
            pid = int(pid)
            if pid <= 1:
                continue
            os.kill(pid, signal.SIGTERM)
            sent += 1
        except (ValueError, OSError, ProcessLookupError):
            continue
    return sent


def engage(db, *, actor: str = "system", reason: str = "emergency stop") -> dict:
    """Engage the switch: cancel queued/running runs and terminate tracked tools."""
    now = utcnow()
    db[RECON_CONTROL].update_one(
        {"_id": CONTROL_GLOBAL},
        {"$set": {"kill_switch": True, "engaged_at": now,
                  "engaged_by": actor, "reason": reason[:500]}},
        upsert=True,
    )
    from core.recon.store import WORKFLOW_RUNS  # local import to avoid cycles

    terminated = 0
    cancelled = db[WORKFLOW_RUNS].update_many(
        {"status": {"$in": [RUN_PENDING, RUN_QUEUED, RUN_RUNNING]}},
        {"$set": {"status": RUN_CANCELLED, "cancel_requested": True,
                  "finished_at": now, "updated_at": now,
                  "error_summary": f"cancelled by kill switch: {reason[:200]}"}},
    ).modified_count
    for doc in db[WORKFLOW_RUNS].find({"status": RUN_CANCELLED, "active_pids": {"$ne": []}},
                                      {"active_pids": 1}):
        terminated += _terminate_pids(doc.get("active_pids"))
    audit(db, AUDIT_KILL_SWITCH, actor=actor, decision="ENGAGED",
          details={"reason": reason, "runs_cancelled": cancelled, "pids_signalled": terminated})
    return {"kill_switch": True, "runs_cancelled": cancelled, "pids_signalled": terminated}


def disengage(db, *, actor: str = "system") -> dict:
    db[RECON_CONTROL].update_one(
        {"_id": CONTROL_GLOBAL},
        {"$set": {"kill_switch": False, "disengaged_at": utcnow(), "disengaged_by": actor}},
        upsert=True,
    )
    audit(db, AUDIT_KILL_SWITCH, actor=actor, decision="DISENGAGED", details={})
    return {"kill_switch": False}
