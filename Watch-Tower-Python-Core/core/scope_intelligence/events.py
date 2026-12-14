"""Structured scope change event generation.

Turns a snapshot diff into persisted ``scope_change_events``
documents. Every event references the snapshot versions it was
derived from, carries a confidence level, an explainable priority
score, and a notification state.
"""

from __future__ import annotations

from core.diff import utcnow
from core.scope_intelligence.models import (
    EVENT_CONFLICT_DETECTED,
    EVENT_RESTRICTION_CHANGED,
    EVENT_RULE_ADDED,
    EVENT_RULE_MODIFIED,
    EVENT_RULE_REMOVED,
    EVENT_SCOPE_EXPANDED,
    EVENT_SCOPE_RESTRICTED,
    IMPACT_EXPANSION,
    IMPACT_NEUTRAL,
    IMPACT_RESTRICTION,
    INCLUSION_IN,
    INCLUSION_OUT,
)
from core.scope_intelligence.scoring import load_weights, score_event
from core.scope_intelligence.store import SCOPE_CHANGE_EVENTS, SCOPE_CONFLICTS


def _rule_summary(rule: dict) -> dict:
    return {k: rule.get(k) for k in (
        "rule_id", "value", "normalized_value", "rule_type", "inclusion", "category", "valid")}


def build_events(program: dict, diff: dict, *, old_snapshot: dict | None,
                 new_snapshot: dict, now=None, weights=None) -> list[dict]:
    """Build (but do not persist) event documents from a diff."""
    now = now or utcnow()
    weights = weights or load_weights()
    is_first = old_snapshot is None
    base = {
        "program_id": program["_id"],
        "source": program.get("source"),
        "slug": program.get("slug"),
        "program_name": program.get("program_name"),
        "old_version": diff.get("old_version"),
        "new_version": diff.get("new_version"),
        "snapshot_id": new_snapshot.get("_id"),
        "detected_at": now,
        "notified": False,
    }
    events: list[dict] = []

    def emit(event_type: str, impact: str, detail: dict, *, rule=None,
             exclusion_added=False, conflict=False, restriction_changed=False,
             confidence: str = "HIGH") -> None:
        scored = score_event(impact=impact, rule=rule, is_exclusion_added=exclusion_added,
                             is_conflict=conflict, restriction_changed=restriction_changed,
                             is_first_version=is_first, weights=weights)
        event = {**base, "event_type": event_type, "impact": impact,
                 "confidence": confidence, "priority": scored["priority"],
                 "priority_score": scored["score"], "priority_factors": scored["factors"],
                 "detail": detail}
        if is_first:
            # The initial snapshot describes existing scope, not a
            # change — keep the events but never notify about them.
            event["notified"] = True
            event["notification_suppressed"] = "initial_snapshot"
        events.append(event)

    for rule in diff.get("added", []):
        impact = IMPACT_EXPANSION if rule["inclusion"] == INCLUSION_IN else IMPACT_RESTRICTION
        emit(EVENT_RULE_ADDED, impact, {"rule": _rule_summary(rule)}, rule=rule,
             exclusion_added=rule["inclusion"] == INCLUSION_OUT)

    for rule in diff.get("removed", []):
        impact = IMPACT_RESTRICTION if rule["inclusion"] == INCLUSION_IN else IMPACT_EXPANSION
        emit(EVENT_RULE_REMOVED, impact, {"rule": _rule_summary(rule)}, rule=rule)

    for mod in diff.get("modified", []):
        changes = mod.get("changes") or {}
        restriction_changed = "restrictions" in changes or "eligibility" in changes
        event_type = EVENT_RESTRICTION_CHANGED if restriction_changed else EVENT_RULE_MODIFIED
        emit(event_type, mod.get("impact", IMPACT_NEUTRAL),
             {"rule": _rule_summary(mod["rule"]), "changes": changes},
             rule=mod["rule"], restriction_changed=restriction_changed)

    for change in diff.get("semantic_changes", []):
        event_type = EVENT_SCOPE_EXPANDED if change["impact"] == IMPACT_EXPANSION else EVENT_SCOPE_RESTRICTED
        emit(event_type, change["impact"],
             {"kind": change["kind"], "note": change.get("note"),
              "old_rule": _rule_summary(change["old"]), "new_rule": _rule_summary(change["new"])},
             rule=change["new"])

    return events


def persist_events(db, events: list[dict]) -> int:
    if not events:
        return 0
    db[SCOPE_CHANGE_EVENTS].insert_many([dict(e) for e in events])
    return len(events)


def record_conflicts(db, program: dict, evaluator, snapshot: dict, *, now=None) -> list[dict]:
    """Detect identical in/out values and persist conflict docs + events."""
    now = now or utcnow()
    conflicts = evaluator.find_conflicting_rules()
    created: list[dict] = []
    weights = load_weights()
    for conflict in conflicts:
        in_rule, out_rule = conflict["in_rule"], conflict["out_rule"]
        existing = db[SCOPE_CONFLICTS].find_one({
            "program_id": program["_id"], "rule_id": in_rule["rule_id"], "resolved": False})
        if existing:
            db[SCOPE_CONFLICTS].update_one(
                {"_id": existing["_id"]},
                {"$set": {"last_seen": now, "last_version": snapshot.get("version_number")}})
            continue
        doc = {
            "program_id": program["_id"],
            "source": program.get("source"),
            "slug": program.get("slug"),
            "program_name": program.get("program_name"),
            "rule_id": in_rule["rule_id"],
            "value": conflict["value"],
            "in_rule": _rule_summary(in_rule),
            "out_rule": _rule_summary(out_rule),
            "resolved": False,
            "resolution": None,
            "first_seen": now,
            "last_seen": now,
            "first_version": snapshot.get("version_number"),
            "last_version": snapshot.get("version_number"),
        }
        db[SCOPE_CONFLICTS].insert_one(doc)
        scored = score_event(impact=IMPACT_NEUTRAL, rule=in_rule, is_conflict=True, weights=weights)
        db[SCOPE_CHANGE_EVENTS].insert_one({
            "program_id": program["_id"],
            "source": program.get("source"),
            "slug": program.get("slug"),
            "program_name": program.get("program_name"),
            "event_type": EVENT_CONFLICT_DETECTED,
            "impact": IMPACT_NEUTRAL,
            "confidence": "HIGH",
            "priority": scored["priority"],
            "priority_score": scored["score"],
            "priority_factors": scored["factors"],
            "detail": {"value": conflict["value"], "in_rule": _rule_summary(in_rule),
                       "out_rule": _rule_summary(out_rule)},
            "old_version": None,
            "new_version": snapshot.get("version_number"),
            "snapshot_id": snapshot.get("_id"),
            "detected_at": now,
            "notified": False,
        })
        created.append(doc)
    return created
