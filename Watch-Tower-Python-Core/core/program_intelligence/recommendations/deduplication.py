"""Idempotent recommendation upserts keyed by a stable dedup_key."""

from __future__ import annotations

import logging

from core.diff import utcnow
from core.program_intelligence.models import RECOMMENDATIONS

log = logging.getLogger(__name__)


def upsert_recommendation(db, doc: dict, *, now=None) -> tuple[dict, bool]:
    """Insert or refresh a recommendation. Returns (document, created)."""
    now = now or utcnow()
    dedup_key = doc.get("dedup_key")
    if not dedup_key:
        raise ValueError("recommendation requires a dedup_key")
    payload = {**doc, "last_seen": now, "updated_at": now}
    existing = db[RECOMMENDATIONS].find_one({"dedup_key": dedup_key})
    if existing is None:
        payload.setdefault("created_at", now)
        payload.setdefault("status", "OPEN")
        payload["seen_count"] = 1
        db[RECOMMENDATIONS].insert_one(payload)
        return payload, True
    # Refresh evidence/score; never resurrect a dismissed/converted/expired rec.
    refreshed = {
        "evidence": payload.get("evidence"),
        "priority_score": payload.get("priority_score"),
        "confidence": payload.get("confidence"),
        "explanation": payload.get("explanation"),
        "recommended_next_action": payload.get("recommended_next_action"),
        "last_seen": now,
        "updated_at": now,
    }
    update = {"$set": refreshed, "$inc": {"seen_count": 1}}
    db[RECOMMENDATIONS].update_one({"_id": existing["_id"]}, update)
    merged = {**existing, **refreshed, "seen_count": (existing.get("seen_count") or 1) + 1}
    return merged, False
