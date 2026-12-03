"""Asset correlation — connect scope changes to the Module 01 inventory.

When a program's scope changes, only the assets that the changed
rules could plausibly affect are re-evaluated (incremental, not a
full rescan). The Module 02 ``ScopeEvaluator`` is authoritative for
the resulting classification. Assets are NEVER deleted on scope
restriction — they are reclassified (``OUT_OF_SCOPE`` /
``UNKNOWN``) and the transition is recorded as an
``ASSET_SCOPE_RECLASSIFIED`` event.
"""

from __future__ import annotations

import logging

from core.asset_intelligence.store import ASSET_PROGRAMS, ASSETS
from core.diff import utcnow
from core.scope_intelligence.evaluator import ScopeEvaluator, _rule_matches, _normalize_asset
from core.scope_intelligence.models import (
    EVENT_ASSET_RECLASSIFIED,
    SCOPE_CONFLICT,
    SCOPE_IN,
    SCOPE_OUT,
)
from core.scope_intelligence.store import SCOPE_CHANGE_EVENTS

log = logging.getLogger(__name__)

# Map Module 01 asset types onto evaluator asset types.
_TYPE_MAP = {
    "DOMAIN": "DOMAIN",
    "SUBDOMAIN": "SUBDOMAIN",
    "IP": "IP",
    "URL": "URL",
}


def changed_rules_of(diff: dict) -> list[dict]:
    rules: list[dict] = []
    rules.extend(diff.get("added") or [])
    rules.extend(diff.get("removed") or [])
    for mod in diff.get("modified") or []:
        rules.append(mod["rule"])
    for sem in diff.get("semantic_changes") or []:
        rules.append(sem["old"])
        rules.append(sem["new"])
    return rules


def asset_affected(changed_rules: list[dict], asset_type: str, canonical: str) -> bool:
    """True when any changed rule (old or new side) matches the asset."""
    mapped = _TYPE_MAP.get(asset_type)
    if mapped is None:
        return False
    normalized = _normalize_asset(canonical, mapped)
    if normalized is None:
        return False
    return any(_rule_matches(rule, mapped, normalized) for rule in changed_rules)


def _merge_statuses(statuses: list[str]) -> str:
    """Module 01 merge semantics: CONFLICT sticky > IN > OUT > UNKNOWN."""
    if SCOPE_CONFLICT in statuses:
        return SCOPE_CONFLICT
    if SCOPE_IN in statuses:
        return SCOPE_IN
    if SCOPE_OUT in statuses:
        return SCOPE_OUT
    return statuses[0] if statuses else "UNKNOWN"


def reclassify_affected_assets(db, program: dict, diff: dict, evaluator: ScopeEvaluator,
                               *, now=None, batch_size: int = 500) -> dict:
    """Re-evaluate only the assets affected by this diff.

    Returns counters: ``{"checked", "affected", "reclassified"}``.
    """
    now = now or utcnow()
    changed = [r for r in changed_rules_of(diff) if r.get("valid", True)]
    counters = {"checked": 0, "affected": 0, "reclassified": 0}
    if not changed:
        return counters

    program_id = program.get("_id")
    cursor = db[ASSET_PROGRAMS].find({"program_id": program_id})
    for assoc in cursor:
        asset = db[ASSETS].find_one({"_id": assoc["asset_id"]})
        if asset is None:
            continue
        counters["checked"] += 1
        asset_type = asset.get("asset_type")
        canonical = asset.get("canonical_value")
        if not asset_affected(changed, asset_type, canonical):
            continue
        counters["affected"] += 1

        mapped = _TYPE_MAP.get(asset_type)
        evaluation = evaluator.evaluate(canonical, mapped)
        new_status = evaluation["scope_status"]
        old_status = assoc.get("scope_status")
        if new_status == old_status:
            continue

        # Update the per-program association (authoritative evaluator).
        db[ASSET_PROGRAMS].update_one(
            {"_id": assoc["_id"]},
            {"$set": {"scope_status": new_status, "last_seen": now,
                      "evidence": {"reason": evaluation["reason"],
                                   "matching_rule": evaluation.get("matching_rule"),
                                   "excluding_rule": evaluation.get("excluding_rule"),
                                   "scope_version": evaluation.get("scope_version")}}},
        )
        # Recompute the asset-level status across all programs.
        statuses = [doc.get("scope_status") or "UNKNOWN"
                    for doc in db[ASSET_PROGRAMS].find({"asset_id": asset["_id"]})]
        merged = _merge_statuses(statuses)
        if merged != asset.get("scope_status"):
            db[ASSETS].update_one({"_id": asset["_id"]},
                                  {"$set": {"scope_status": merged, "updated_at": now}})

        db[SCOPE_CHANGE_EVENTS].insert_one({
            "program_id": program_id,
            "source": program.get("source"),
            "slug": program.get("slug"),
            "program_name": program.get("program_name"),
            "event_type": EVENT_ASSET_RECLASSIFIED,
            "impact": "NEUTRAL",
            "confidence": "HIGH",
            "priority": "MEDIUM" if new_status in (SCOPE_OUT, SCOPE_CONFLICT) else "LOW",
            "priority_score": 45.0 if new_status in (SCOPE_OUT, SCOPE_CONFLICT) else 25.0,
            "priority_factors": [{"factor": "asset_reclassified", "points": 0,
                                  "detail": f"{canonical}: {old_status} -> {new_status}"}],
            "detail": {
                "asset_id": asset["_id"],
                "asset": canonical,
                "asset_type": asset_type,
                "old_status": old_status,
                "new_status": new_status,
                "reason": evaluation["reason"],
            },
            "old_version": diff.get("old_version"),
            "new_version": diff.get("new_version"),
            "snapshot_id": None,
            "detected_at": now,
            "notified": False,
        })
        counters["reclassified"] += 1

    return counters
