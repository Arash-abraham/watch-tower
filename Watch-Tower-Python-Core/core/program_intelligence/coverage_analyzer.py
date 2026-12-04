"""Underexplored-scope detection with explicit, honest gap states.

States:
  NOT_DISCOVERED   no matching asset has been observed for an in-scope entry
  NOT_YET_SCANNED  assets known, but no HTTP/technology evidence collected
  SCAN_FAILED      recent recon activity for the program failed
  SCANNED_EMPTY    recon ran successfully without resolving the entry
  UNAVAILABLE      data could not be evaluated (e.g. invalid rule)
  UNCERTAIN        evidence is ambiguous — manual review required

Suggestions always reference Module 05 workflows; nothing is launched
automatically and authorization gates are never bypassed.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from core.asset_intelligence.store import ASSETS
from core.diff import utcnow
from core.program_intelligence.timeutils import aware
from core.recon.store import WORKFLOW_RUNS
from core.scope_intelligence import rules as rules_mod
from core.scope_intelligence.evaluator import ScopeEvaluator
from core.scope_intelligence.models import INCLUSION_IN, INCLUSION_OUT
from core.technology_intelligence.store import TECHNOLOGY_OBSERVATIONS

log = logging.getLogger(__name__)

STALE_DAYS = 30
SCAN_WINDOW_DAYS = 90

# Map entry problem -> suggested built-in Module 05 workflow (never launched)
WORKFLOW_FOR_GAP = {
    "domain": "passive-asset-discovery",
    "wildcard": "passive-asset-discovery",
    "ip": "http-asset-enrichment",
    "url": "http-asset-enrichment",
    "api": "endpoint-intelligence",
    "technology": "technology-refresh",
}


def _gap_state(recon_runs: list[dict]) -> str:
    if not recon_runs:
        return "NOT_YET_SCANNED"
    failures = sum(1 for r in recon_runs if str(r.get("status", "")).upper() in {"FAILED", "ERROR", "CANCELLED"})
    if failures and failures >= len(recon_runs) / 2:
        return "SCAN_FAILED"
    return "SCANNED_EMPTY"


def analyze_coverage(db, program_id, *, now=None, max_gaps: int = 100) -> dict:
    now = now or utcnow()
    cutoff = now - timedelta(days=SCAN_WINDOW_DAYS)
    program = db["programs"].find_one({"_id": program_id})
    if program is None:
        raise ValueError(f"program {program_id!r} not found")

    parsed = rules_mod.parse_program_rules(program)
    in_rules = [r for r in parsed if r.get("inclusion") == INCLUSION_IN]
    out_rules = [r for r in parsed if r.get("inclusion") == INCLUSION_OUT]

    try:
        assets = list(db[ASSETS].find({"program_ids": program_id}))
    except Exception as exc:  # noqa: BLE001
        log.warning("assets unavailable for coverage %s: %s", program_id, exc)
        assets = []

    evaluator = ScopeEvaluator(in_rules + out_rules, program_id=program_id)
    rule_hits: dict[str, list[dict]] = {}
    http_without_tech: list[dict] = []
    asset_ids = [a["_id"] for a in assets if a.get("_id") is not None]
    tech_asset_ids: set = set()
    if asset_ids:
        try:
            for obs in db[TECHNOLOGY_OBSERVATIONS].find(
                    {"asset_id": {"$in": asset_ids}, "status": "ACTIVE"}, {"asset_id": 1}).limit(5000):
                tech_asset_ids.add(obs.get("asset_id"))
        except Exception as exc:  # noqa: BLE001
            log.warning("technology observations unavailable: %s", exc)

    stale_assets: list[dict] = []
    for asset in assets:
        value = asset.get("canonical_value")
        asset_type = str(asset.get("asset_type") or "SUBDOMAIN")
        eval_type = asset_type if asset_type in {"DOMAIN", "SUBDOMAIN", "HOSTNAME", "IP", "URL"} else "SUBDOMAIN"
        if value:
            result = evaluator.evaluate(value, eval_type)
            if result["scope_status"] == "IN_SCOPE":
                rule_id = (result.get("matching_rule") or {}).get("rule_id")
                if rule_id:
                    rule_hits.setdefault(rule_id, []).append(asset)
        last_seen = aware(asset.get("last_seen"))
        if last_seen and last_seen < now - timedelta(days=STALE_DAYS):
            stale_assets.append({"asset_id": asset.get("_id"), "value": value,
                                 "last_seen": last_seen})
        if (asset.get("status") == "ACTIVE" and asset.get("_id") is not None
                and asset["_id"] not in tech_asset_ids):
            http_without_tech.append({"asset_id": asset["_id"], "value": value,
                                      "asset_type": asset_type,
                                      "state": "NOT_YET_SCANNED"})

    try:
        recon_runs = list(db[WORKFLOW_RUNS].find(
            {"$or": [{"program_id": program_id}, {"target_program_id": program_id}],
             "created_at": {"$gte": cutoff}}, {"status": 1, "created_at": 1}).limit(100))
    except Exception as exc:  # noqa: BLE001
        log.warning("recon runs unavailable for coverage: %s", exc)
        recon_runs = []

    gaps: list[dict] = []
    for rule in in_rules:
        hits = rule_hits.get(rule["rule_id"], [])
        if hits:
            continue
        if not rule.get("valid", True):
            state = "UNAVAILABLE"
        elif not recon_runs:
            state = "NOT_YET_SCANNED"
        else:
            state = "SCAN_FAILED" if _gap_state(recon_runs) == "SCAN_FAILED" else "SCANNED_EMPTY"
        gap_kind = _gap_kind(rule)
        gaps.append({
            "entry": rule.get("normalized_value") or rule.get("value"),
            "rule_type": rule.get("rule_type"),
            "state": state,
            "suggested_workflow": WORKFLOW_FOR_GAP.get(gap_kind, "passive-asset-discovery"),
            "suggested_action": (f"Review and, with explicit approval, run Module 05 workflow "
                                 f"'{WORKFLOW_FOR_GAP.get(gap_kind, 'passive-asset-discovery')}' "
                                 f"against {rule.get('value')} — workflows are never launched automatically"),
            "rationale": "no authorized asset has been observed matching this in-scope entry",
        })
        if len(gaps) >= max_gaps:
            break

    for asset in http_without_tech[:max_gaps]:
        gaps.append({
            "entry": asset.get("value"),
            "rule_type": None,
            "asset_id": asset.get("asset_id"),
            "state": "NOT_YET_SCANNED",
            "suggested_workflow": "technology-refresh",
            "suggested_action": ("HTTP-reachable asset without technology observations — consider "
                                 "a Module 05 technology-refresh run with explicit approval"),
            "rationale": "asset is reachable but carries no technology fingerprint observations",
        })

    covered = len(rule_hits)
    coverage_pct = round(covered / len(in_rules), 4) if in_rules else None
    return {
        "program_id": program_id,
        "total_in_scope_entries": len(in_rules),
        "covered_entries": covered,
        "coverage_pct": coverage_pct,
        "gaps": gaps[:max_gaps],
        "gap_count": len(gaps[:max_gaps]),
        "stale_observations": stale_assets[:max_gaps],
        "stale_count": len(stale_assets),
        "recon_runs_in_window": len(recon_runs),
        "scan_state": _gap_state(recon_runs) if recon_runs else "NOT_YET_SCANNED",
        "provenance": "module02+module05-derived",
    }


def _gap_kind(rule: dict) -> str:
    rule_type = str(rule.get("rule_type") or "")
    if rule_type.startswith("WILDCARD"):
        return "wildcard"
    if rule_type.startswith("EXACT_DOMAIN"):
        return "domain"
    if rule_type.startswith("CIDR") or rule_type.startswith("IP"):
        return "ip"
    if rule_type.startswith("URL"):
        return "url"
    return "domain"
