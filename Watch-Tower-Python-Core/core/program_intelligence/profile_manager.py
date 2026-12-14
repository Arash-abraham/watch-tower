"""Build and maintain normalized program intelligence profiles."""

from __future__ import annotations

import logging

from core.diff import utcnow
from core.program_intelligence.models import (
    POLICY_HISTORY, PROGRAM_EVENTS, PROFILES, REWARD_HISTORY,
)
from core.program_intelligence import store
from core.program_intelligence.providers import get_provider

log = logging.getLogger(__name__)

# Event types emitted into program_intelligence_events
EVENT_PROFILE_CREATED = "PROGRAM_PROFILE_CREATED"
EVENT_PROFILE_UPDATED = "PROGRAM_PROFILE_UPDATED"
EVENT_POLICY_CHANGED = "PROGRAM_POLICY_CHANGED"
EVENT_REWARD_CHANGED = "PROGRAM_REWARD_CHANGED"
EVENT_STATUS_CHANGED = "PROGRAM_STATUS_CHANGED"
EVENT_SCOPE_CHANGED = "PROGRAM_SCOPE_CHANGED"  # emitted by scope analyzer path


def _record_history_and_events(db, program: dict, profile: dict, changes: list[dict], *, now) -> list[dict]:
    emitted = []
    for change in changes:
        change_type = change["change_type"]
        entry = {"program_id": program["_id"], "source": program.get("source"),
                 "change_type": change_type, "field": change.get("field"),
                 "previous": change.get("previous"), "current": change.get("current"),
                 "recorded_at": now}
        if change_type == "REWARD_POLICY_CHANGED":
            db[REWARD_HISTORY].insert_one(entry)
            event_type = EVENT_REWARD_CHANGED
        elif change_type == "PROGRAM_STATUS_CHANGED":
            event_type = EVENT_STATUS_CHANGED
        else:  # POLICY_CHANGED
            db[POLICY_HISTORY].insert_one(entry)
            event_type = EVENT_POLICY_CHANGED
        db[PROGRAM_EVENTS].insert_one({
            "program_id": program["_id"], "source": program.get("source"),
            "event_type": event_type, "occurred_at": now, "observed_at": now,
            "summary": f"{change_type}{': ' + change['field'] if change.get('field') else ''}",
            "evidence": {"previous": change.get("previous"), "current": change.get("current"),
                         "program_url": program.get("program_url")},
            "provenance": "provider-dataset",
        })
        emitted.append(entry)
    return emitted


def build_profile(program: dict, *, now=None) -> dict:
    """Compute the profile document for a stored program (no writes)."""
    now = now or utcnow()
    provider = get_provider(program.get("source"))
    reward = provider.reward_info(program)
    policy = provider.policy_info(program)
    status = provider.program_status(program)
    return {
        "program_id": program["_id"],
        "source": program.get("source"),
        "slug": program.get("slug"),
        "platform_program_id": (program.get("meta") or {}).get("id") or program.get("slug"),
        "program_name": program.get("program_name"),
        "organization": program.get("program_name"),
        "program_url": program.get("program_url"),
        "status": status["status"],
        "active": status["active"],
        "visibility": status.get("visibility"),
        "min_bounty": reward["min_bounty"],
        "max_bounty": reward["max_bounty"],
        "currency": reward["currency"],
        "offers_bounties": reward["offers_bounties"],
        "managed": reward.get("managed"),
        "reward": reward,
        "policy": policy,
        "asset_type_counts": _asset_type_counts(program),
        "scope_summary": {
            "scopes": len(program.get("scopes") or []),
            "out_scopes": len(program.get("outScopes") or []),
            "asset_types": sorted(set(program.get("asset_types") or [])),
        },
        "conflicts": list(program.get("conflicts") or []),
        "last_observed_at": program.get("last_synced_at") or now,
        "first_seen_at": program.get("first_seen_at"),
        "last_synced_at": program.get("last_synced_at"),
        "updated_at": now,
        "provenance": {
            "source": f"{program.get('source')} public dataset",
            "collected_at": program.get("last_synced_at") or now,
        },
    }


def _asset_type_counts(program: dict) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry in (program.get("scope_details") or {}).get("in") or []:
        if isinstance(entry, dict):
            counts[str(entry.get("type") or "unknown")] = counts.get(str(entry.get("type") or "unknown"), 0) + 1
    return counts


def sync_program_profile(db, program: dict, *, now=None) -> dict:
    """Upsert the profile for one program; records change history.

    Returns {"created": bool, "updated": bool, "changes": [...], "profile_id": _id}.
    """
    now = now or utcnow()
    store.ensure_program_intelligence_indexes(db)
    provider = get_provider(program.get("source"))
    existing = db[PROFILES].find_one({"program_id": program["_id"]})
    profile = build_profile(program, now=now)
    # Diff the denormalized copy of the previous normalized program stored
    # inside the existing profile — never the full programs collection doc.
    previous_program = (existing or {}).get("_program_snapshot")
    changes = provider.detect_changes(previous_program, program, now=now) if existing else []

    doc = dict(profile)
    doc["_program_snapshot"] = {
        "meta": program.get("meta"), "active": program.get("active"),
        "program_url": program.get("program_url"), "scopes": program.get("scopes"),
        "outScopes": program.get("outScopes"),
    }
    if existing is None:
        db[PROFILES].insert_one(doc)
        db[PROGRAM_EVENTS].insert_one({
            "program_id": program["_id"], "source": program.get("source"),
            "event_type": EVENT_PROFILE_CREATED, "occurred_at": now,
            "summary": f"Program profile created for {program.get('program_name')}",
            "evidence": {"program_url": program.get("program_url")},
            "provenance": "provider-dataset",
        })
        return {"created": True, "updated": False, "changes": [], "profile_id": doc.get("_id")}
    db[PROFILES].update_one({"_id": existing["_id"]},
                            {"$set": doc})
    recorded = _record_history_and_events(db, program, profile, changes, now=now)
    if recorded:
        db[PROGRAM_EVENTS].insert_one({
            "program_id": program["_id"], "source": program.get("source"),
            "event_type": EVENT_PROFILE_UPDATED, "occurred_at": now,
            "summary": f"Program profile refreshed ({len(recorded)} change(s))",
            "evidence": {"changed_fields": [c.get("field") or c["change_type"] for c in recorded],
                         "program_url": program.get("program_url")},
            "provenance": "provider-dataset",
        })
    return {"created": False, "updated": True, "changes": recorded, "profile_id": existing["_id"]}


def sync_all(db, *, now=None, limit: int | None = None) -> dict:
    """Refresh profiles for every stored program. No network access."""
    query = {}
    created = updated = failed = 0
    cursor = db["programs"].find(query)
    if limit:
        cursor = cursor.limit(limit)
    for program in cursor:
        try:
            result = sync_program_profile(db, program, now=now)
            created += 1 if result["created"] else 0
            updated += 0 if result["created"] else 1
        except Exception as exc:  # noqa: BLE001 - one bad program must not abort the pass
            failed += 1
            log.warning("profile sync failed for program %s: %s", program.get("_id"), exc)
    return {"created": created, "updated": updated, "failed": failed}
