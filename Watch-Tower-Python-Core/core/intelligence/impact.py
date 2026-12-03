"""Impact analysis: explainable, evidence-preserving factor extraction.

Impact describes *what is affected and how directly* — it feeds the
priority engine but keeps raw counts available for the API. Unique
assets are counted once regardless of how many events mention them,
and inferred impact is kept apart from direct impact.
"""

from __future__ import annotations

from core.intelligence.models import (
    CATEGORY_ASSET_DISCOVERY, CATEGORY_CERTIFICATE_CHANGE, CATEGORY_DNS_CHANGE,
    CATEGORY_INFRASTRUCTURE_CHANGE, CATEGORY_PROGRAM_CHANGE,
    CATEGORY_RELATIONSHIP_CHANGE, CATEGORY_SCOPE_CHANGE,
    CATEGORY_TECHNOLOGY_CHANGE, CATEGORY_TECHNOLOGY_EXPOSURE,
)

_INFRA_CATEGORIES = {CATEGORY_DNS_CHANGE, CATEGORY_INFRASTRUCTURE_CHANGE,
                     CATEGORY_CERTIFICATE_CHANGE, CATEGORY_RELATIONSHIP_CHANGE}


def analyze_impact(events: list[dict]) -> dict:
    """Aggregate explainable impact facts from a group of unique events."""
    assets = {e["asset_id"] for e in events if e.get("asset_id") is not None}
    programs = {e["program_id"] for e in events if e.get("program_id") is not None}

    scope_expansions = 0
    scope_restrictions = 0
    newly_in_scope = 0
    newly_out_of_scope = 0
    for event in events:
        if event.get("event_category") != CATEGORY_SCOPE_CHANGE:
            continue
        impact = (event.get("evidence") or {}).get("impact") or \
            (event.get("metadata") or {}).get("impact")
        if impact == "EXPANSION":
            scope_expansions += 1
        elif impact == "RESTRICTION":
            scope_restrictions += 1
        if event.get("event_type") in ("ASSET_SCOPE_RECLASSIFIED",
                                       "SCOPE_CLASSIFICATION_CHANGED"):
            new = event.get("new_value") or {}
            status = new.get("scope_status") if isinstance(new, dict) else None
            if status == "IN_SCOPE":
                newly_in_scope += 1
            elif status == "OUT_OF_SCOPE":
                newly_out_of_scope += 1

    new_assets = sum(1 for e in events
                     if e.get("event_category") == CATEGORY_ASSET_DISCOVERY
                     and e.get("event_type") in ("ASSET_DISCOVERED", "ASSET_REDISCOVERED"))
    tech_changes = sum(1 for e in events
                       if e.get("event_category") == CATEGORY_TECHNOLOGY_CHANGE)
    exposure_signals = sum(1 for e in events
                           if e.get("event_category") == CATEGORY_TECHNOLOGY_EXPOSURE)
    infra_changes = sum(1 for e in events
                        if e.get("event_category") in _INFRA_CATEGORIES)
    program_changes = sum(1 for e in events
                          if e.get("event_category") == CATEGORY_PROGRAM_CHANGE)

    scope_statuses = {e.get("scope_status_at_event") for e in events} - {None}

    return {
        "affected_assets": len(assets),
        "affected_programs": len(programs),
        "scope": {
            "expansions": scope_expansions,
            "restrictions": scope_restrictions,
            "newly_in_scope": newly_in_scope,
            "newly_out_of_scope": newly_out_of_scope,
        },
        "assets": {
            "new_or_rediscovered": new_assets,
            "scope_statuses_observed": sorted(scope_statuses),
        },
        "technology": {
            "changes": tech_changes,
            "exposure_signals": exposure_signals,
        },
        "infrastructure": {"changes": infra_changes},
        "program": {"changes": program_changes},
        "direct": True,
        "notes": [
            "unique assets counted once regardless of event count",
            "exposure signals are review leads, not confirmed vulnerabilities",
        ],
    }
