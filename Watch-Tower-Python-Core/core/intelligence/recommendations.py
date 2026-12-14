"""Safe, deterministic review recommendations (section 15).

Recommendations are passive review steps by default. Active-assessment
wording only appears when the observed scope status is IN_SCOPE, and
even then it points at the program's own authorization — never at
exploitation. No recommendation ever promises a finding.
"""

from __future__ import annotations

from core.intelligence.models import (
    CATEGORY_ASSET_DISCOVERY, CATEGORY_CERTIFICATE_CHANGE, CATEGORY_DNS_CHANGE,
    CATEGORY_INFRASTRUCTURE_CHANGE, CATEGORY_PROGRAM_CHANGE,
    CATEGORY_PROVIDER_HEALTH, CATEGORY_RELATIONSHIP_CHANGE,
    CATEGORY_SCOPE_CHANGE, CATEGORY_TECHNOLOGY_CHANGE,
    CATEGORY_TECHNOLOGY_EXPOSURE,
)

_BASE = {
    CATEGORY_ASSET_DISCOVERY: [
        "Review the newly observed hostname and confirm it belongs to the program.",
        "Check whether related assets are already in the inventory.",
    ],
    CATEGORY_SCOPE_CHANGE: [
        "Read the current program scope rules and restrictions before anything else.",
        "Compare the previous and the new scope version in the diff viewer.",
    ],
    CATEGORY_DNS_CHANGE: [
        "Compare the previous and current DNS records for the asset.",
        "Check whether the new DNS target points to known program infrastructure.",
    ],
    CATEGORY_CERTIFICATE_CHANGE: [
        "Compare the previous and current certificate (issuer, SANs, validity).",
        "Check whether new SAN entries reveal hosts already known to the inventory.",
    ],
    CATEGORY_INFRASTRUCTURE_CHANGE: [
        "Review the infrastructure change (IP, hosting, CDN attribution) and its evidence.",
    ],
    CATEGORY_RELATIONSHIP_CHANGE: [
        "Inspect the updated asset relationship in the graph view.",
    ],
    CATEGORY_TECHNOLOGY_CHANGE: [
        "Inspect the technology change evidence (headers, HTML, scripts).",
        "Verify the detected version against the stored evidence — detection is conservative.",
    ],
    CATEGORY_TECHNOLOGY_EXPOSURE: [
        "Manually verify the advisory or end-of-life match before drawing any conclusion.",
        "Treat the match as a review lead: version detection and advisory ranges are conservative.",
    ],
    CATEGORY_PROGRAM_CHANGE: [
        "Review the program's current status and policy page.",
    ],
    CATEGORY_PROVIDER_HEALTH: [
        "Check collector/provider health; this is observability, not an asset change.",
    ],
}

_SCOPE_NOTES = {
    "IN_SCOPE": "The observed scope status was IN_SCOPE at event time; re-check "
                "current scope before any authorized active assessment.",
    "OUT_OF_SCOPE": "The asset was OUT_OF_SCOPE at event time: passive review only — "
                    "no active testing.",
    "UNKNOWN": "Scope status is UNKNOWN: treat as unauthorized until the scope "
               "evaluator confirms otherwise — passive review only.",
    "CONFLICT": "Scope rules conflict for this asset: resolve the conflict before "
                "any active work — passive review only.",
}


def recommend(incident: dict) -> list[dict]:
    """Deterministic recommendations for an incident document."""
    categories = incident.get("categories") or \
        ([incident.get("category")] if incident.get("category") else [])
    steps: list[dict] = []
    seen: set[str] = set()
    for category in categories:
        for text in _BASE.get(category, []):
            if text not in seen:
                seen.add(text)
                steps.append({"category": category, "text": text, "kind": "passive_review"})

    statuses = set((incident.get("impact") or {}).get("assets", {})
                   .get("scope_statuses_observed") or [])
    note_status = None
    for status in ("OUT_OF_SCOPE", "CONFLICT", "UNKNOWN", "IN_SCOPE"):
        if status in statuses:
            note_status = status  # most restrictive note wins
            break
    if note_status is None:
        note_status = "UNKNOWN"
    steps.append({
        "category": "SCOPE",
        "text": _SCOPE_NOTES[note_status],
        "kind": "authorization_note",
    })
    steps.append({
        "category": "GENERAL",
        "text": "No recommendation implies a vulnerability exists; prioritize, "
                "verify evidence, and respect the program policy.",
        "kind": "disclaimer",
    })
    return steps
