"""Capped artifact persistence.

Raw tool output is never stored wholesale. Each artifact stores at most
``MAX_ARTIFACT_RECORDS`` records totalling at most ``MAX_ARTIFACT_INLINE_BYTES``
of JSON; anything larger is flagged ``truncated`` and only counts/keys are
kept. A run is capped at ``MAX_ARTIFACTS_PER_RUN`` artifacts.
"""

from __future__ import annotations

import json
import logging

from core.diff import utcnow
from core.recon.models import (
    MAX_ARTIFACTS_PER_RUN, MAX_ARTIFACT_INLINE_BYTES, MAX_ARTIFACT_RECORDS,
)
from core.recon.store import WORKFLOW_ARTIFACTS, WORKFLOW_RUNS

log = logging.getLogger(__name__)


def _size(records: list) -> int:
    try:
        return len(json.dumps(records, default=str).encode("utf-8"))
    except (TypeError, ValueError):
        return MAX_ARTIFACT_INLINE_BYTES + 1


def store_artifact(db, *, run_id, step_id, program_id, artifact_type, name,
                   records, asset_id=None, workflow_id=None) -> dict | None:
    """Persist one capped artifact. Returns the stored document (or None)."""
    existing = db[WORKFLOW_ARTIFACTS].count_documents({"run_id": run_id})
    if existing >= MAX_ARTIFACTS_PER_RUN:
        log.warning("run %s reached artifact cap (%s); dropping artifact %s",
                    run_id, MAX_ARTIFACTS_PER_RUN, name)
        return None

    records = list(records or [])
    total = len(records)
    kept = records[:MAX_ARTIFACT_RECORDS]
    truncated = total > len(kept)
    while kept:
        size = _size(kept)
        if size <= MAX_ARTIFACT_INLINE_BYTES:
            break
        kept = kept[: max(1, len(kept) // 2)]
        truncated = True
    else:
        size = 0
    if not kept and records:
        # Individual records are too large: store only a summary.
        kept = []
        truncated = True
        size = 0

    now = utcnow()
    doc = {
        "run_id": run_id,
        "step_id": step_id,
        "workflow_id": workflow_id,
        "program_id": program_id,
        "asset_id": asset_id,
        "artifact_type": artifact_type,
        "name": str(name)[:200],
        "record_count": total,
        "stored_records": len(kept),
        "truncated": truncated,
        "inline_bytes": size,
        "records": kept,
        "created_at": now,
    }
    result = db[WORKFLOW_ARTIFACTS].insert_one(doc)
    doc["_id"] = result.inserted_id
    db[WORKFLOW_RUNS].update_one({"_id": run_id}, {"$inc": {"artifact_count": 1},
                                                    "$set": {"updated_at": now}})
    return doc


def list_artifacts(db, *, run_id=None, program_id=None, artifact_type=None,
                   asset_id=None, limit: int = 50, skip: int = 0) -> list[dict]:
    query: dict = {}
    if run_id is not None:
        query["run_id"] = run_id
    if program_id is not None:
        query["program_id"] = program_id
    if artifact_type:
        query["artifact_type"] = artifact_type
    if asset_id is not None:
        query["asset_id"] = asset_id
    return list(db[WORKFLOW_ARTIFACTS].find(query).sort("created_at", -1)
                .skip(max(0, skip)).limit(max(1, min(limit, 200))))
