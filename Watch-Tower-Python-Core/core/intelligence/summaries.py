"""Deterministic intelligence summaries and digest text.

No model provider is required: these summaries are assembled from
stored facts and always reference their incident/event identifiers.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from core.intelligence.models import PRIORITY_RANK, utcnow
from core.intelligence.store import INTEL_EVENTS, INTEL_INCIDENTS


def incident_line(incident: dict) -> str:
    score = incident.get("priority_score")
    return (f"[{incident.get('priority')}] {incident.get('title')} — "
            f"score {score}/100, {incident.get('event_count', 0)} event(s), "
            f"status {incident.get('status')} (incident {incident.get('_id')})")


def daily_summary(db, *, now: datetime | None = None,
                  hours: int = 24, limit: int = 20) -> dict:
    """Deterministic change summary for the last ``hours``."""
    now = now or utcnow()
    since = now - timedelta(hours=hours)
    incidents = list(db[INTEL_INCIDENTS].find({"last_seen": {"$gte": since}}))
    incidents.sort(key=lambda i: (PRIORITY_RANK.get(i.get("priority"), 9),
                                  -(i.get("priority_score") or 0)))
    events_total = db[INTEL_EVENTS].count_documents(
        {"occurred_at": {"$gte": since}, "noise": {"$ne": True}})
    noise_total = db[INTEL_EVENTS].count_documents(
        {"occurred_at": {"$gte": since}, "noise": True})
    by_category: dict[str, int] = {}
    for incident in incidents:
        key = incident.get("category") or "UNKNOWN"
        by_category[key] = by_category.get(key, 0) + 1
    return {
        "window_hours": hours,
        "generated_at": now,
        "events": events_total,
        "noise_filtered": noise_total,
        "incidents": len(incidents),
        "by_category": by_category,
        "top_incidents": [incident_line(i) for i in incidents[:limit]],
        "incident_ids": [i["_id"] for i in incidents[:limit]],
    }


def render_digest(summary: dict) -> str:
    lines = [
        f"Watch Tower intelligence digest (last {summary['window_hours']}h)",
        f"events: {summary['events']} (noise filtered: {summary['noise_filtered']}), "
        f"incidents touched: {summary['incidents']}",
    ]
    if summary["by_category"]:
        parts = ", ".join(f"{k}: {v}" for k, v in sorted(summary["by_category"].items()))
        lines.append(f"by category — {parts}")
    lines.extend(summary["top_incidents"])
    lines.append("Scores rank review effort; nothing here is a confirmed vulnerability.")
    return "\n".join(lines)
