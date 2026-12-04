"""Immutable scope snapshot management.

One snapshot = one meaningful scope state of one program. Rules:

* a new version is created only when the normalized scope hash
  changes (raw-only changes update ``raw_hashes`` for auditing);
* snapshots are never updated in place — the manager only ever
  inserts new documents;
* failed collections never create versions and never touch the
  current snapshot.
"""

from __future__ import annotations

import logging
from typing import Any

from core.diff import utcnow
from core.scope_intelligence import rules as rules_mod
from core.scope_intelligence.store import SCOPE_RULES, SCOPE_SNAPSHOTS, ensure_scope_indexes

log = logging.getLogger(__name__)


class SnapshotManager:
    def __init__(self, db):
        self.db = db
        ensure_scope_indexes(db)

    # ------------------------------------------------------------------

    def latest(self, program_id) -> dict | None:
        return self.db[SCOPE_SNAPSHOTS].find_one(
            {"program_id": program_id}, sort=[("version_number", -1)])

    def get_version(self, program_id, version_number: int) -> dict | None:
        return self.db[SCOPE_SNAPSHOTS].find_one(
            {"program_id": program_id, "version_number": int(version_number)})

    # ------------------------------------------------------------------

    def record(self, program: dict, *, now=None, collection_status: str = "SUCCESS") -> dict:
        """Record the current scope of a stored program document.

        Returns ``{"snapshot": doc|None, "created": bool, "previous": doc|None,
        "rules": [...]}.`` ``created`` is False when the normalized scope
        is unchanged (no new version).
        """
        now = now or utcnow()
        program_id = program["_id"]
        parsed = rules_mod.parse_program_rules(program)
        normalized_hash = rules_mod.scope_hash(parsed)
        source_hash = rules_mod.raw_hash(program)

        previous = self.latest(program_id)
        if previous is not None and previous.get("normalized_scope_hash") == normalized_hash:
            # No semantic change. Record the raw hash for auditing when
            # the raw representation moved without semantic impact.
            if source_hash not in (previous.get("raw_hashes") or [previous.get("source_hash")]):
                self.db[SCOPE_SNAPSHOTS].update_one(
                    {"_id": previous["_id"]},
                    {"$addToSet": {"raw_hashes": source_hash}},
                )
            self._touch_rules(program_id, parsed, previous["version_number"], now)
            return {"snapshot": previous, "created": False, "previous": previous, "rules": parsed}

        version_number = (previous["version_number"] + 1) if previous else 1
        document = {
            "program_id": program_id,
            "source": program.get("source"),
            "slug": program.get("slug"),
            "program_name": program.get("program_name"),
            "version_number": version_number,
            "source_hash": source_hash,
            "raw_hashes": [source_hash],
            "normalized_scope_hash": normalized_hash,
            "raw_scope": {
                "scopes": list(program.get("scopes") or []),
                "outScopes": list(program.get("outScopes") or []),
                "scope_details": program.get("scope_details") or {},
            },
            "normalized_scope": parsed,
            "rule_count": len(parsed),
            "collection_status": collection_status,
            "collected_at": now,
            "created_at": now,
        }
        self.db[SCOPE_SNAPSHOTS].insert_one(document)
        self._touch_rules(program_id, parsed, version_number, now)
        return {
            "snapshot": self.get_version(program_id, version_number),
            "created": True,
            "previous": previous,
            "rules": parsed,
        }

    # ------------------------------------------------------------------

    def _touch_rules(self, program_id, parsed: list[dict], version_number: int, now) -> None:
        """Maintain the ``scope_rules`` explorer view (current rules)."""
        seen_ids = []
        for rule in parsed:
            seen_ids.append(rule["rule_id"])
            self.db[SCOPE_RULES].update_one(
                {"program_id": program_id, "rule_id": rule["rule_id"]},
                {
                    "$setOnInsert": {
                        "program_id": program_id,
                        "rule_id": rule["rule_id"],
                        "first_seen": now,
                        "first_version": version_number,
                    },
                    "$set": {
                        "value": rule["value"],
                        "normalized_value": rule.get("normalized_value"),
                        "rule_type": rule["rule_type"],
                        "inclusion": rule["inclusion"],
                        "category": rule.get("category"),
                        "originals": rule.get("originals") or [],
                        "description": rule.get("description"),
                        "restrictions": rule.get("restrictions") or {},
                        "eligibility": rule.get("eligibility") or {},
                        "valid": bool(rule.get("valid")),
                        "source": rule.get("source"),
                        "last_seen": now,
                        "last_version": version_number,
                        "active": True,
                    },
                },
                upsert=True,
            )
        # Rules not present in this version become inactive (never deleted).
        self.db[SCOPE_RULES].update_many(
            {"program_id": program_id, "rule_id": {"$nin": seen_ids}, "active": True},
            {"$set": {"active": False, "last_version_active": version_number - 1}},
        )

    # ------------------------------------------------------------------

    def versions(self, program_id, *, limit: int = 50) -> list[dict]:
        cursor = self.db[SCOPE_SNAPSHOTS].find(
            {"program_id": program_id},
            {"raw_scope": 0, "normalized_scope": 0},
        ).sort("version_number", -1).limit(limit)
        return list(cursor)
