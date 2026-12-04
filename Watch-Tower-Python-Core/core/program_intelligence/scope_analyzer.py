"""Scope statistics and authorization-aware coverage for a program.

Authorization is delegated to Module 02's evaluator (rules + evaluator),
never to string resemblance. Coverage means: an in-scope rule that at
least one *authorized, observed* asset matches.
"""

from __future__ import annotations

import logging
from collections import Counter

from core.asset_intelligence.store import ASSETS
from core.scope_intelligence import rules as rules_mod
from core.scope_intelligence.evaluator import ScopeEvaluator
from core.scope_intelligence.models import INCLUSION_IN, INCLUSION_OUT
from core.scope_intelligence.snapshots import SnapshotManager

log = logging.getLogger(__name__)

MAX_EVALUATIONS = 20000  # hard cap; results carry the flag when truncated


def _asset_eval_type(asset: dict) -> str:
    t = asset.get("asset_type")
    if t in {"DOMAIN", "SUBDOMAIN", "HOSTNAME"}:
        return t
    if t == "IP":
        return "IP"
    if t == "URL":
        return "URL"
    return str(t or "SUBDOMAIN")


def analyze_scope(db, program_id, *, now=None) -> dict:
    program = db["programs"].find_one({"_id": program_id})
    if program is None:
        raise ValueError(f"program {program_id!r} not found")

    parsed = rules_mod.parse_program_rules(program)
    in_rules = [r for r in parsed if r.get("inclusion") == INCLUSION_IN]
    out_rules = [r for r in parsed if r.get("inclusion") == INCLUSION_OUT]

    by_type = Counter(r["rule_type"] for r in in_rules)
    by_type_out = Counter(r["rule_type"] for r in out_rules)
    wildcard = sum(1 for r in in_rules if r["rule_type"] == "WILDCARD_DOMAIN")
    cidr = sum(1 for r in in_rules if r["rule_type"] == "CIDR_RANGE")
    ip = sum(1 for r in in_rules if r["rule_type"] == "IP_ADDRESS")
    domains = sum(1 for r in in_rules if r["rule_type"] == "EXACT_DOMAIN")
    urls = sum(1 for r in in_rules if r["rule_type"] in {"URL", "URL_PATTERN"})

    snapshot = None
    try:
        snapshot = SnapshotManager(db).latest(program_id)
    except Exception as exc:  # noqa: BLE001 - snapshot store optional
        log.warning("scope snapshot unavailable for %s: %s", program_id, exc)

    assets = list(db[ASSETS].find({"program_ids": program_id}).limit(MAX_EVALUATIONS + 1))
    truncated = len(assets) > MAX_EVALUATIONS
    assets = assets[:MAX_EVALUATIONS]

    covered_rule_ids: set[str] = set()
    asset_status = Counter(a.get("scope_status") or "UNKNOWN" for a in assets)
    in_scope_assets = 0
    evaluator = ScopeEvaluator(in_rules + out_rules, version_number=(snapshot or {}).get("version_number"),
                               program_id=program_id)
    for asset in assets:
        value = asset.get("canonical_value")
        if not value:
            continue
        result = evaluator.evaluate(value, _asset_eval_type(asset))
        if result["scope_status"] == "IN_SCOPE":
            in_scope_assets += 1
            rule = result.get("matching_rule") or {}
            if rule.get("rule_id"):
                covered_rule_ids.add(rule["rule_id"])

    covered = len(covered_rule_ids)
    coverage_pct = round(covered / len(in_rules), 4) if in_rules else None

    return {
        "program_id": program_id,
        "snapshot_version": (snapshot or {}).get("version_number"),
        "total_scope_entries": len(in_rules),
        "total_outscope_entries": len(out_rules),
        "domains": domains,
        "wildcards": wildcard,
        "ip_ranges": cidr,
        "ip_addresses": ip,
        "urls_apis": urls,
        "rule_type_breakdown": dict(by_type),
        "out_rule_type_breakdown": dict(by_type_out),
        "verified_in_scope_assets": in_scope_assets,
        "linked_assets": len(assets),
        "asset_scope_status": dict(asset_status),
        "covered_scope_entries": covered,
        "coverage_pct": coverage_pct,
        "evaluations_truncated": truncated,
        "provenance": {"scope_source": program.get("source"),
                       "collected_at": program.get("last_synced_at"),
                       "evaluator": "module02-scope-intelligence"},
    }


def scope_history(db, program_id, *, limit: int = 25) -> list[dict]:
    try:
        manager = SnapshotManager(db)
        return manager.versions(program_id, limit=limit)
    except Exception as exc:  # noqa: BLE001
        log.warning("scope history unavailable for %s: %s", program_id, exc)
        return []
