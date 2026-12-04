"""Technology intelligence integration for a program (Module 03 reuse).

Advisory-labelled technologies are prioritization signals only — never
claims that a vulnerability exists. Applicability is qualified in the
advisory service.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta

from core.asset_intelligence.store import ASSETS
from core.diff import utcnow
from core.program_intelligence.timeutils import aware
from core.technology_intelligence.store import TECHNOLOGY_OBSERVATIONS

log = logging.getLogger(__name__)


def analyze_technologies(db, program_id, *, now=None, window_days: int = 30) -> dict:
    now = now or utcnow()
    cutoff = now - timedelta(days=window_days)
    try:
        asset_ids = [a["_id"] for a in db[ASSETS].find({"program_ids": program_id}, {"_id": 1})]
    except Exception as exc:  # noqa: BLE001
        log.warning("asset lookup failed for %s: %s", program_id, exc)
        return {"available": False, "program_id": program_id, "reason": str(exc),
                "distinct_technologies": 0, "by_technology": {}, "advisory_signals": {}}
    if not asset_ids:
        return {"available": True, "program_id": program_id, "distinct_technologies": 0,
                "by_technology": {}, "version_precision": {}, "advisory_signals": {},
                "changed_in_window": 0, "asset_count": 0,
                "provenance": "module03-technology-intelligence"}

    try:
        observations = list(db[TECHNOLOGY_OBSERVATIONS].find(
            {"asset_id": {"$in": asset_ids}, "status": "ACTIVE"}))
    except Exception as exc:  # noqa: BLE001
        log.warning("technology observations unavailable for %s: %s", program_id, exc)
        return {"available": False, "program_id": program_id, "reason": str(exc),
                "distinct_technologies": 0, "by_technology": {}, "advisory_signals": {}}

    by_tech = Counter(o.get("technology") for o in observations)
    precision = Counter(o.get("version_precision") or "UNKNOWN" for o in observations)
    exposure_signals = Counter()
    potentially_relevant = 0
    applicability_confirmed = 0
    changed_in_window = 0
    for obs in observations:
        exposure = obs.get("exposure") or {}
        labels = exposure.get("labels") or []
        for label in labels:
            exposure_signals[label] += 1
        if "ADVISORY_MATCH" in labels:
            applicability_confirmed += len(exposure.get("matches") or [])
        elif labels:
            potentially_relevant += 1
        updated = aware(obs.get("updated_at"))
        created = aware(obs.get("created_at"))
        last_seen = aware(obs.get("last_seen"))
        reference = updated or last_seen or now
        if reference >= cutoff and updated and created and updated != created:
            changed_in_window += 1

    return {
        "available": True,
        "program_id": program_id,
        "asset_count": len({str(o.get("asset_id")) for o in observations}),
        "distinct_technologies": len(by_tech),
        "by_technology": dict(by_tech.most_common(50)),
        "version_precision": dict(precision),
        "advisory_signals": dict(exposure_signals),
        "potentially_relevant_count": potentially_relevant,
        "applicability_confirmed_count": applicability_confirmed,
        "changed_in_window": changed_in_window,
        "window_days": window_days,
        "disclaimer": ("technology and advisory data are review signals, not confirmed "
                       "vulnerabilities; applicability must be verified per asset"),
        "provenance": "module03-technology-intelligence",
    }
