"""Intelligence incidents: creation, grouping, lifecycle, audit.

* Incidents are created from correlation groups and updated when new
  events arrive for the same ``correlation_key`` while the incident is
  still active.
* Resolved/dismissed incidents REOPEN automatically when relevant new
  evidence appears (configurable), with an audit entry.
* Source events are never deleted — dismissing or resolving an
  incident only changes the incident document.
* Every manual action writes an ``intelligence_audit_logs`` entry and
  appends to the incident's ``status_history``.
"""

from __future__ import annotations

import logging
from datetime import datetime

from core.intelligence.impact import analyze_impact
from core.intelligence.models import (
    INCIDENT_ACTIVE_STATUSES, INCIDENT_OPEN, INCIDENT_REOPENED,
    INCIDENT_TRANSITIONS, STATUS_CORRELATED, utcnow,
)
from core.intelligence.priority import score_incident
from core.intelligence.store import (
    INTEL_AUDIT_LOGS, INTEL_EVENTS, INTEL_INCIDENTS, INTEL_SCORES,
)

log = logging.getLogger(__name__)


class TransitionError(ValueError):
    """Raised for an invalid lifecycle transition."""


def _title_for(group: dict, events: list[dict]) -> str:
    category = (group.get("category") or "CHANGE").replace("_", " ").title()
    program_name = None
    hostname = None
    for event in events:
        evidence = event.get("evidence") or {}
        program_name = program_name or evidence.get("program_name")
        hostname = hostname or evidence.get("hostname") or \
            (event.get("metadata") or {}).get("hostname")
    subject = hostname or program_name or group.get("correlation_key", "")
    return f"{category}: {subject}"[:160]


def _summary_for(group: dict, events: list[dict]) -> str:
    categories = ", ".join(group.get("categories") or [])
    return (f"{len(events)} correlated event(s) across "
            f"{max(1, len(group.get('asset_ids') or []))} asset(s); "
            f"signal categories: {categories or 'n/a'}.")


class IncidentManager:
    def __init__(self, db, *, weights: dict | None = None,
                 auto_reopen: bool = True):
        self.db = db
        self.weights = weights
        self.auto_reopen = auto_reopen

    # ------------------------------------------------------------------
    # automatic grouping
    # ------------------------------------------------------------------
    def sync_groups(self, groups: list[dict], now: datetime | None = None) -> dict:
        now = now or utcnow()
        created = updated = reopened = 0
        for group in groups:
            if not group.get("events"):
                continue
            incident = self._find_attachable(group["correlation_key"])
            if incident is None:
                self._create(group, now)
                created += 1
            else:
                was_closed = incident["status"] not in INCIDENT_ACTIVE_STATUSES
                if was_closed and not self.auto_reopen:
                    self._create(group, now)
                    created += 1
                    continue
                self._attach(incident, group, now, reopen=was_closed)
                if was_closed:
                    reopened += 1
                else:
                    updated += 1
        return {"created": created, "updated": updated, "reopened": reopened}

    def _find_attachable(self, key: str) -> dict | None:
        active = self.db[INTEL_INCIDENTS].find_one(
            {"correlation_key": key, "status": {"$in": list(INCIDENT_ACTIVE_STATUSES)}},
            sort=[("last_seen", -1)])
        if active:
            return active
        if self.auto_reopen:
            return self.db[INTEL_INCIDENTS].find_one(
                {"correlation_key": key}, sort=[("last_seen", -1)])
        return None

    def _create(self, group: dict, now: datetime) -> None:
        events = group["events"]
        impact = analyze_impact(events)
        scoring = score_incident(events, weights=self.weights, now=now)
        incident = {
            "title": _title_for(group, events),
            "summary": _summary_for(group, events),
            "category": group.get("category"),
            "categories": group.get("categories") or [],
            "correlation_key": group["correlation_key"],
            "correlation_evidence": group.get("evidence") or [],
            "program_id": (group.get("program_ids") or [None])[0],
            "primary_asset_id": (group.get("asset_ids") or [None])[0],
            "related_asset_ids": group.get("asset_ids") or [],
            "related_event_ids": list(group["event_ids"]),
            "event_count": len(group["event_ids"]),
            "status": INCIDENT_OPEN,
            "status_history": [{"status": INCIDENT_OPEN, "actor": "engine",
                                "note": "incident created from correlation group",
                                "at": now}],
            "assigned_to": None,
            "notes": [],
            "tags": [],
            "impact": impact,
            "priority": scoring["priority"],
            "priority_score": scoring["score"],
            "score_explanation": scoring,
            "confidence": round(sum(float(e.get("confidence", 0)) for e in events)
                                / max(1, len(events)), 4),
            "notified": False,
            "first_seen": group["first_seen"],
            "last_seen": group["last_seen"],
            "created_at": now,
            "updated_at": now,
        }
        result = self.db[INTEL_INCIDENTS].insert_one(incident)
        self._mark_events(group["event_ids"], result.inserted_id, now)
        self._record_score(result.inserted_id, scoring)

    def _attach(self, incident: dict, group: dict, now: datetime,
                *, reopen: bool) -> None:
        all_event_ids = list(incident.get("related_event_ids") or [])
        for event_id in group["event_ids"]:
            if event_id not in all_event_ids:
                all_event_ids.append(event_id)
        events = list(self.db[INTEL_EVENTS].find({"_id": {"$in": all_event_ids}}))
        impact = analyze_impact(events)
        scoring = score_incident(events, weights=self.weights, now=now)
        related_assets = set(incident.get("related_asset_ids") or []) | \
            set(group.get("asset_ids") or [])
        categories = sorted(set(incident.get("categories") or []) |
                            set(group.get("categories") or []))
        update = {
            "related_event_ids": all_event_ids,
            "event_count": len(all_event_ids),
            "related_asset_ids": list(related_assets),
            "categories": categories,
            "impact": impact,
            "priority": scoring["priority"],
            "priority_score": scoring["score"],
            "score_explanation": scoring,
            "last_seen": max(incident.get("last_seen") or group["last_seen"],
                             group["last_seen"]),
            "updated_at": now,
            # New evidence means the incident deserves another look.
            "notified": False,
        }
        push = {}
        if reopen:
            update["status"] = INCIDENT_REOPENED
            push["status_history"] = {
                "status": INCIDENT_REOPENED, "actor": "engine",
                "note": f"reopened: {len(group['event_ids'])} new correlated event(s)",
                "at": now,
            }
            self._audit(incident["_id"], "reopen", "engine",
                        {"new_events": len(group["event_ids"])}, now)
        operations = {"$set": update}
        if push:
            operations["$push"] = push
        self.db[INTEL_INCIDENTS].update_one({"_id": incident["_id"]}, operations)
        self._mark_events(group["event_ids"], incident["_id"], now)
        self._record_score(incident["_id"], scoring)

    def _mark_events(self, event_ids: list, incident_id, now: datetime) -> None:
        self.db[INTEL_EVENTS].update_many(
            {"_id": {"$in": list(event_ids)}},
            {"$set": {"incident_id": incident_id,
                      "processing_status": STATUS_CORRELATED,
                      "updated_at": now}})

    def _record_score(self, incident_id, scoring: dict) -> None:
        record = dict(scoring)
        record["incident_id"] = incident_id
        self.db[INTEL_SCORES].insert_one(record)

    # ------------------------------------------------------------------
    # manual lifecycle
    # ------------------------------------------------------------------
    def transition(self, incident_id, new_status: str, *, actor: str,
                   note: str | None = None, now: datetime | None = None) -> dict:
        now = now or utcnow()
        incident = self.db[INTEL_INCIDENTS].find_one({"_id": incident_id})
        if incident is None:
            raise TransitionError("incident not found")
        allowed = INCIDENT_TRANSITIONS.get(incident["status"], set())
        if new_status not in allowed:
            raise TransitionError(
                f"cannot move {incident['status']} -> {new_status}")
        entry = {"status": new_status, "actor": actor, "note": note, "at": now}
        self.db[INTEL_INCIDENTS].update_one(
            {"_id": incident_id},
            {"$set": {"status": new_status, "updated_at": now},
             "$push": {"status_history": entry}})
        self._audit(incident_id, f"status:{new_status.lower()}", actor,
                    {"from": incident["status"], "note": note}, now)
        return entry

    def assign(self, incident_id, assignee: str | None, *, actor: str,
               now: datetime | None = None) -> None:
        now = now or utcnow()
        self.db[INTEL_INCIDENTS].update_one(
            {"_id": incident_id},
            {"$set": {"assigned_to": assignee, "updated_at": now}})
        self._audit(incident_id, "assign", actor, {"assignee": assignee}, now)

    def add_note(self, incident_id, text: str, *, actor: str,
                 now: datetime | None = None) -> None:
        now = now or utcnow()
        self.db[INTEL_INCIDENTS].update_one(
            {"_id": incident_id},
            {"$push": {"notes": {"text": text, "actor": actor, "at": now}},
             "$set": {"updated_at": now}})
        self._audit(incident_id, "note", actor, {"text": text[:500]}, now)

    def detach_event(self, incident_id, event_id, *, actor: str,
                     reason: str | None = None,
                     now: datetime | None = None) -> None:
        """Remove a wrongly associated event (audited; event survives)."""
        now = now or utcnow()
        incident = self.db[INTEL_INCIDENTS].find_one({"_id": incident_id})
        if incident is None:
            raise TransitionError("incident not found")
        remaining = [e for e in incident.get("related_event_ids") or []
                     if e != event_id]
        events = list(self.db[INTEL_EVENTS].find({"_id": {"$in": remaining}}))
        scoring = score_incident(events, weights=self.weights, now=now)
        self.db[INTEL_INCIDENTS].update_one(
            {"_id": incident_id},
            {"$set": {"related_event_ids": remaining,
                      "event_count": len(remaining),
                      "impact": analyze_impact(events),
                      "priority": scoring["priority"],
                      "priority_score": scoring["score"],
                      "score_explanation": scoring,
                      "updated_at": now}})
        self.db[INTEL_EVENTS].update_one(
            {"_id": event_id},
            {"$set": {"incident_id": None, "updated_at": now}})
        self._record_score(incident_id, scoring)
        self._audit(incident_id, "detach_event", actor,
                    {"event_id": event_id, "reason": reason}, now)

    def _audit(self, incident_id, action: str, actor: str, detail: dict,
               now: datetime) -> None:
        self.db[INTEL_AUDIT_LOGS].insert_one({
            "incident_id": incident_id,
            "action": action,
            "actor": actor,
            "detail": detail or {},
            "created_at": now,
        })
