"""Recon notifications — meaningful events only, deduplicated per run."""

from __future__ import annotations

import logging
import os
from typing import Any

from core.diff import utcnow
from core.recon.store import (
    CONTROL_NOTIFY_STATE, RECON_CONTROL, WORKFLOW_RUNS, WORKFLOW_SCHEDULES,
)

log = logging.getLogger(__name__)

MAX_TRACKED_RUNS = 500


def _significant(run: dict) -> bool:
    if run.get("status") == "FAILED":
        return True
    if int(run.get("discovered_assets") or 0) > 0:
        return True
    summary = run.get("notification_context") or {}
    if any(int(summary.get(key) or 0) > 0
           for key in ("services", "endpoints", "findings", "new_assets")):
        return True
    return False


def _already_sent(db, run_id: str) -> bool:
    doc = db[RECON_CONTROL].find_one({"_id": CONTROL_NOTIFY_STATE}) or {}
    return run_id in (doc.get("sent") or {})


def _mark_sent(db, run_id: str, now) -> None:
    doc = db[RECON_CONTROL].find_one({"_id": CONTROL_NOTIFY_STATE}) or {}
    sent = dict(doc.get("sent") or {})
    sent[run_id] = now
    if len(sent) > MAX_TRACKED_RUNS:  # drop oldest
        for key, _ in sorted(sent.items(), key=lambda item: item[1])[: len(sent) - MAX_TRACKED_RUNS]:
            sent.pop(key, None)
    db[RECON_CONTROL].update_one(
        {"_id": CONTROL_NOTIFY_STATE},
        {"$set": {"sent": sent, "updated_at": now}},
        upsert=True,
    )


def build_message(run: dict, *, program_name: str | None = None,
                  workflow_name: str | None = None, dashboard_url: str | None = None) -> str:
    context = run.get("notification_context") or {}
    status = run.get("status") or "?"
    marker = {"COMPLETED": "+", "COMPLETED_WITH_WARNINGS": "~",
              "FAILED": "x", "CANCELLED": "!"}.get(status, "·")
    lines = [
        f"WATCH TOWER — recon workflow {status.lower()}",
        f"{marker} {workflow_name or run.get('workflow_key') or 'workflow'}",
        f"program: {program_name or run.get('program_id') or 'n/a'}",
        f"run: {run.get('_id')}",
    ]
    counts = []
    if run.get("discovered_assets"):
        counts.append(f"new assets {run['discovered_assets']}")
    if context.get("services"):
        counts.append(f"HTTP services {context['services']}")
    if context.get("endpoints"):
        counts.append(f"endpoints {context['endpoints']}")
    if context.get("findings"):
        counts.append(f"safe-check findings {context['findings']}")
    if counts:
        lines.append("discoveries: " + ", ".join(counts))
    if run.get("error_summary"):
        lines.append(f"error: {str(run['error_summary'])[:200]}")
    if dashboard_url:
        lines.append(f"open: {dashboard_url}/intel")
    return "\n".join(lines)[:3800]


def send_run_notification(db, run_id) -> dict:
    """Notify about one finished run; at most once per run (deduplicated)."""
    from bson import ObjectId

    try:
        oid = ObjectId(str(run_id))
    except Exception:  # noqa: BLE001
        return {"sent": False, "reason": "invalid run id"}
    run = db[WORKFLOW_RUNS].find_one({"_id": oid})
    if not run:
        return {"sent": False, "reason": "run not found"}
    if run.get("status") not in {"COMPLETED", "COMPLETED_WITH_WARNINGS", "FAILED", "CANCELLED"}:
        return {"sent": False, "reason": "run is not finished"}
    if _already_sent(db, str(oid)):
        return {"sent": False, "reason": "already notified"}
    if not _significant(run):
        return {"sent": False, "reason": "not significant"}

    from core import notifier

    program_name = run.get("program_name")
    if not program_name and run.get("program_id"):
        try:
            program = db["programs"].find_one({"_id": run["program_id"]}, {"program_name": 1})
            program_name = (program or {}).get("program_name")
        except Exception:  # noqa: BLE001
            program_name = None
    dashboard_url = os.getenv("FRONTEND_URL") or os.getenv("DASHBOARD_URL")
    text = build_message(run, program_name=program_name,
                         workflow_name=run.get("workflow_name"),
                         dashboard_url=dashboard_url)

    channels = notifier.configured_channels()
    sent = []
    for channel in channels:
        try:
            if notifier.send(channel, text):
                sent.append(channel)
        except Exception:  # noqa: BLE001 - one failing channel must not block the others
            log.exception("recon notification failed for channel %s", channel)
    if sent or channels:
        _mark_sent(db, str(oid), utcnow())
    return {"sent": bool(sent), "channels": sent}
