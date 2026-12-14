"""Asset Intelligence Engine: ingest -> normalize -> identify -> classify.

The engine is the single write path for the unified inventory. Every
provider (subdomain, DNS, IP/ASN, certificate, technology, cloud)
produces :class:`~core.asset_intelligence.models.Observation` objects
and the engine upserts them idempotently:

* one document per ``(asset_type, canonical_value)``;
* ``first_seen`` is never overwritten, ``last_seen`` always advances;
* scope is reclassified against current program rules on every write;
* relationships, observations and events are appended, never rewritten.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime

from core.asset_intelligence import history, identity, normalizer
from core.asset_intelligence.models import (
    EVENT_ASSET_DISCOVERED,
    EVENT_ASSET_REDISCOVERED,
    EVENT_ASSOCIATION_CHANGED,
    EVENT_SCOPE_CHANGED,
    Observation,
    REL_ASSOCIATED_WITH_PROGRAM,
    REL_DISCOVERED_BY,
    REL_HAS_SUBDOMAIN,
    SCOPE_UNKNOWN,
    STATUS_ACTIVE,
)
from core.asset_intelligence.scope_resolver import ScopeResolver
from core.asset_intelligence.store import (
    ASSET_EVENTS,
    ASSET_OBSERVATIONS,
    ASSET_PROGRAMS,
    ASSETS,
    ASSET_RELATIONSHIPS,
    ensure_asset_indexes,
)
from core.diff import utcnow

log = logging.getLogger(__name__)


class AssetIntelligenceEngine:
    def __init__(self, db, *, inactive_after_misses: int = 3):
        self.db = db
        self.inactive_after_misses = max(1, inactive_after_misses)
        ensure_asset_indexes(db)

    # ------------------------------------------------------------------
    # Low-level upserts
    # ------------------------------------------------------------------

    def upsert_asset(self, asset_type: str, value, *, now: datetime | None = None,
                     confidence: float = 1.0, metadata: dict | None = None,
                     providers: list[str] | None = None) -> dict | None:
        """Insert or touch one asset. Returns the stored document."""
        canonical = identity.canonical_value(asset_type, value)
        if canonical is None:
            return None
        now = now or utcnow()
        normalized = canonical.lower() if isinstance(canonical, str) else canonical
        insert_only = {
            "normalized_value": normalized,
            "display_value": identity.display_value(asset_type, canonical),
            "scope_status": SCOPE_UNKNOWN,
            "first_seen": now,
            "created_at": now,
            "metadata": metadata or {},
            "program_ids": [],
        }
        result = self.db[ASSETS].update_one(
            {"asset_type": asset_type, "canonical_value": canonical},
            {
                "$setOnInsert": insert_only,
                "$set": {"last_seen": now, "updated_at": now, "status": STATUS_ACTIVE, "miss_count": 0},
                "$max": {"confidence": float(confidence)},
                "$addToSet": {"providers": {"$each": sorted(set(providers or []))}},
            },
            upsert=True,
        )
        asset = self.db[ASSETS].find_one({"asset_type": asset_type, "canonical_value": canonical})
        if result.upserted_id is not None and asset is not None:
            self._emit(EVENT_ASSET_DISCOVERED, asset["_id"], source=(providers or [None])[0],
                       confidence=confidence, metadata={"canonical_value": canonical})
        elif asset is not None:
            self._emit(EVENT_ASSET_REDISCOVERED, asset["_id"], source=(providers or [None])[0],
                       confidence=confidence, metadata={"canonical_value": canonical})
        return asset

    def _emit(self, event_type: str, asset_id, *, program_id=None, previous=None, new=None,
              source=None, confidence=1.0, metadata=None, now=None) -> None:
        event = history.make_event(event_type, asset_id, program_id=program_id, previous=previous,
                                   new=new, source=source, confidence=confidence, metadata=metadata,
                                   timestamp=now)
        self.db[ASSET_EVENTS].insert_one(event)

    def record_observation(self, asset_id, observation: Observation, now: datetime | None = None) -> None:
        self.db[ASSET_OBSERVATIONS].insert_one({
            "asset_id": asset_id,
            "provider": observation.provider,
            "observation_type": observation.asset_type,
            "observed_value": observation.value,
            "metadata": observation.metadata or {},
            "confidence": float(observation.confidence),
            "observed_at": now or observation.observed_at or utcnow(),
        })

    def upsert_relationship(self, source_id, target_id, relationship_type: str, *, evidence: str = "",
                            provider: str | None = None, confidence: float = 1.0,
                            now: datetime | None = None) -> None:
        if source_id is None or target_id is None or source_id == target_id:
            return
        now = now or utcnow()
        self.db[ASSET_RELATIONSHIPS].update_one(
            {"source_asset_id": source_id, "target_asset_id": target_id, "relationship_type": relationship_type},
            {
                "$setOnInsert": {
                    "source_asset_id": source_id,
                    "target_asset_id": target_id,
                    "relationship_type": relationship_type,
                    "first_seen": now,
                    "status": STATUS_ACTIVE,
                },
                "$set": {"last_seen": now, "status": STATUS_ACTIVE, "evidence": evidence, "provider": provider},
                "$max": {"confidence": float(confidence)},
            },
            upsert=True,
        )

    def associate_program(self, asset: dict, program: dict, scope_status: str, evidence: dict,
                          now: datetime | None = None) -> None:
        """Link an asset to a program (idempotent)."""
        if asset is None or program is None or program.get("_id") is None:
            return
        now = now or utcnow()
        program_id = program["_id"]
        existing = self.db[ASSET_PROGRAMS].find_one({"asset_id": asset["_id"], "program_id": program_id})
        self.db[ASSET_PROGRAMS].update_one(
            {"asset_id": asset["_id"], "program_id": program_id},
            {
                "$setOnInsert": {"asset_id": asset["_id"], "program_id": program_id, "first_seen": now},
                "$set": {"last_seen": now, "scope_status": scope_status, "evidence": evidence,
                         "source": program.get("source"), "slug": program.get("slug")},
            },
            upsert=True,
        )
        self.db[ASSETS].update_one({"_id": asset["_id"]}, {"$addToSet": {"program_ids": program_id}})
        if existing is None:
            self._emit(EVENT_ASSOCIATION_CHANGED, asset["_id"], program_id=program_id,
                       new={"program_id": str(program_id)}, metadata={"slug": program.get("slug")})
        # Program pseudo-asset for the graph.
        program_asset = self.upsert_asset("DISCOVERY_SOURCE", f"program:{program.get('source')}:{program.get('slug')}",
                                          now=now, providers=["scope"])
        if program_asset is not None:
            self.upsert_relationship(asset["_id"], program_asset["_id"], REL_ASSOCIATED_WITH_PROGRAM,
                                     evidence=f"associated with {program.get('source')}/{program.get('slug')}",
                                     provider="scope", now=now)

    def classify_and_store_scope(self, asset: dict, program: dict, now: datetime | None = None) -> str:
        """Reclassify one asset against one program and persist changes."""
        resolver = ScopeResolver(program)
        status, evidence = resolver.classify(asset["asset_type"], asset["canonical_value"])
        previous = asset.get("scope_status")
        # The asset-level scope_status is the most permissive across
        # programs (IN_SCOPE wins over UNKNOWN, CONFLICT is sticky).
        current = self.db[ASSETS].find_one({"_id": asset["_id"]}, {"scope_status": 1}) or {}
        stored = current.get("scope_status", previous)
        if stored == "CONFLICT" or status == "CONFLICT":
            merged = "CONFLICT"
        elif stored == "IN_SCOPE" or status == "IN_SCOPE":
            merged = "IN_SCOPE"
        elif stored == "OUT_OF_SCOPE" or status == "OUT_OF_SCOPE":
            merged = "OUT_OF_SCOPE"
        else:
            merged = status
        if merged != stored:
            self.db[ASSETS].update_one({"_id": asset["_id"]}, {"$set": {"scope_status": merged, "updated_at": now or utcnow()}})
            self._emit(EVENT_SCOPE_CHANGED, asset["_id"], program_id=program.get("_id"),
                       previous={"scope_status": stored}, new={"scope_status": merged},
                       metadata={"evidence": evidence})
        self.associate_program(asset, program, status, evidence, now=now)
        return merged

    # ------------------------------------------------------------------
    # High-level ingestion
    # ------------------------------------------------------------------

    def ingest_observation(self, observation: Observation, program: dict | None = None,
                           now: datetime | None = None) -> dict | None:
        """Normalize, upsert, classify and relate one observation."""
        now = now or observation.observed_at or utcnow()
        asset = self.upsert_asset(observation.asset_type, observation.value, now=now,
                                  confidence=observation.confidence, metadata=observation.metadata,
                                  providers=[observation.provider])
        if asset is None:
            log.debug("rejected unnormalizable observation from %s: %r", observation.provider, observation.value)
            return None
        self.record_observation(asset["_id"], observation, now=now)

        # Provider pseudo-asset + DISCOVERED_BY edge.
        provider_asset = self.upsert_asset("DISCOVERY_SOURCE", observation.provider, now=now, providers=[observation.provider])
        if provider_asset is not None:
            self.upsert_relationship(asset["_id"], provider_asset["_id"], REL_DISCOVERED_BY,
                                     evidence=f"observed by {observation.provider}", provider=observation.provider,
                                     confidence=observation.confidence, now=now)

        # Domain hierarchy: subdomain -> registrable domain.
        if asset["asset_type"] in {"DOMAIN", "SUBDOMAIN"}:
            bare = asset["canonical_value"][2:] if asset["canonical_value"].startswith("*.") else asset["canonical_value"]
            reg = normalizer.registrable_domain(bare)
            if reg and reg != bare:
                parent = self.upsert_asset("DOMAIN", reg, now=now, providers=[observation.provider])
                if parent is not None:
                    self.upsert_relationship(parent["_id"], asset["_id"], REL_HAS_SUBDOMAIN,
                                             evidence=f"{bare} is a subdomain of {reg}",
                                             provider=observation.provider, confidence=observation.confidence, now=now)
            elif asset["asset_type"] == "SUBDOMAIN" and reg == bare:
                # Reclassify: it is the registrable domain itself.
                pass

        if program is not None:
            self.classify_and_store_scope(asset, program, now=now)
        return asset

    def ingest_program_scopes(self, program: dict, now: datetime | None = None) -> dict:
        """Create inventory assets from a program's declared scopes.

        Declared scopes are authoritative inventory (confidence 1.0),
        unlike discovered names which stay UNKNOWN until a rule matches.
        """
        now = now or utcnow()
        counts = {"assets": 0, "rejected": 0}
        for entry in list(program.get("scopes") or []) + list(program.get("outScopes") or []):
            if not isinstance(entry, str):
                counts["rejected"] += 1
                continue
            raw = entry.strip()
            if not raw:
                continue
            asset_type = None
            value = raw
            if raw.startswith("*."):
                asset_type = "SUBDOMAIN"
                value = raw
            elif normalizer.normalize_ip(raw):
                asset_type = "IP"
            elif raw.lower().startswith(("http://", "https://")):
                asset_type = "URL"
            elif normalizer.normalize_hostname(raw, allow_wildcard=True):
                host = normalizer.normalize_hostname(raw, allow_wildcard=True)
                bare = host[2:] if host.startswith("*.") else host
                asset_type = "DOMAIN" if bare == normalizer.registrable_domain(bare) else "SUBDOMAIN"
            if asset_type is None:
                counts["rejected"] += 1
                continue
            asset = self.ingest_observation(
                Observation(provider="scope", asset_type=asset_type, value=value,
                            metadata={"declared_scope": raw}, confidence=1.0,
                            source=program.get("source"), slug=program.get("slug")),
                program=program, now=now,
            )
            if asset is not None:
                counts["assets"] += 1
        return counts

    def reevaluate_program(self, program: dict, now: datetime | None = None) -> int:
        """Reclassify every asset associated with a program after scope change."""
        now = now or utcnow()
        program_id = program.get("_id")
        if program_id is None:
            return 0
        associations = list(self.db[ASSET_PROGRAMS].find({"program_id": program_id}))
        count = 0
        for assoc in associations:
            asset = self.db[ASSETS].find_one({"_id": assoc["asset_id"]})
            if asset is not None:
                self.classify_and_store_scope(asset, program, now=now)
                count += 1
        return count

    def mark_stale_assets(self, now: datetime | None = None, *, threshold_misses: int | None = None) -> int:
        """Transition assets missing from recent runs to INACTIVE.

        Assets are never deleted. ``miss_count`` is incremented by
        callers per completed discovery cycle; this helper only flips
        status once the threshold is reached.
        """
        threshold = threshold_misses or self.inactive_after_misses
        result = self.db[ASSETS].update_many(
            {"status": STATUS_ACTIVE, "miss_count": {"$gte": threshold}},
            {"$set": {"status": "INACTIVE", "updated_at": now or utcnow()}},
        )
        return result.modified_count

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    def traverse(self, asset_id, *, depth: int = 1, limit: int = 200, direction: str = "both") -> dict:
        """BFS relationship traversal with server-side limits."""
        depth = max(1, min(depth, 3))
        limit = max(1, min(limit, 500))
        seen: set = {asset_id}
        frontier: list = [asset_id]
        edges: list[dict] = []
        for _ in range(depth):
            next_frontier: list = []
            for node in frontier:
                if direction == "out":
                    query: dict = {"source_asset_id": node}
                elif direction == "in":
                    query = {"target_asset_id": node}
                else:
                    query = {"$or": [{"source_asset_id": node}, {"target_asset_id": node}]}
                cursor = self.db[ASSET_RELATIONSHIPS].find(query).limit(limit)
                for edge in cursor:
                    edges.append(edge)
                    for endpoint in (edge["source_asset_id"], edge["target_asset_id"]):
                        if endpoint not in seen:
                            seen.add(endpoint)
                            next_frontier.append(endpoint)
                    if len(edges) >= limit:
                        break
                if len(edges) >= limit:
                    break
            frontier = next_frontier
            if not frontier or len(edges) >= limit:
                break
        nodes = list(self.db[ASSETS].find({"_id": {"$in": list(seen)}}))
        return {"nodes": nodes, "edges": edges[:limit], "truncated": len(edges) >= limit}

    def statistics(self) -> dict:
        """Aggregates for the overview dashboard (real DB data only)."""
        assets = self.db[ASSETS]
        by_type: dict[str, int] = {}
        for row in assets.aggregate([{"$group": {"_id": "$asset_type", "count": {"$sum": 1}}}]):
            by_type[row["_id"]] = row["count"]
        by_scope: dict[str, int] = {}
        for row in assets.aggregate([{"$group": {"_id": "$scope_status", "count": {"$sum": 1}}}]):
            by_scope[row["_id"]] = row["count"]
        by_provider: dict[str, int] = {}
        for row in assets.aggregate([{"$unwind": "$providers"}, {"$group": {"_id": "$providers", "count": {"$sum": 1}}}]):
            by_provider[row["_id"]] = row["count"]
        day_ago = utcnow()
        from datetime import timedelta

        day_ago = day_ago - timedelta(days=1)
        return {
            "total_assets": assets.count_documents({}),
            "active_assets": assets.count_documents({"status": STATUS_ACTIVE}),
            "new_24h": assets.count_documents({"first_seen": {"$gte": day_ago}}),
            "by_type": by_type,
            "by_scope": by_scope,
            "by_provider": by_provider,
            "unique_ips": by_type.get("IP", 0),
            "unique_domains": by_type.get("DOMAIN", 0) + by_type.get("SUBDOMAIN", 0),
            "unique_asns": by_type.get("ASN", 0),
            "certificates": self.db["certificates"].count_documents({}),
            "technologies": self.db["technologies"].count_documents({}),
            "recent_events": list(self.db[ASSET_EVENTS].find().sort("timestamp", -1).limit(20)),
            "top_programs": list(
                self.db[ASSET_PROGRAMS].aggregate(
                    [{"$group": {"_id": "$program_id", "assets": {"$sum": 1}}}, {"$sort": {"assets": -1}}, {"$limit": 10}]
                )
            ),
        }

    @staticmethod
    def idempotency_key(program_id, providers: list[str], target: str) -> str:
        raw = f"{program_id}|{','.join(sorted(providers))}|{target}"
        return hashlib.sha256(raw.encode()).hexdigest()
