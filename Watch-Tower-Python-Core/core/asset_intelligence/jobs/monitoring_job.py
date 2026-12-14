"""Monitoring jobs: DNS snapshots, certificate expiry, stale assets."""

from __future__ import annotations

import logging
from datetime import timedelta

from core.asset_intelligence import history
from core.asset_intelligence.engine import AssetIntelligenceEngine
from core.asset_intelligence.models import (
    EVENT_CERT_EXPIRING,
    REL_RESOLVES_TO,
    REL_USES_CERTIFICATE,
)
from core.asset_intelligence.store import CERTIFICATES, DNS_RECORDS, TECHNOLOGIES
from core.diff import utcnow

log = logging.getLogger(__name__)


class MonitoringRunner:
    def __init__(self, db, engine: AssetIntelligenceEngine | None = None):
        self.db = db
        self.engine = engine or AssetIntelligenceEngine(db)

    def store_dns_snapshot(self, hostname: str, snapshot: list[dict], asset_id=None,
                           provider: str = "dns", now=None) -> list[dict]:
        """Persist one snapshot and emit diff events vs the previous one."""
        now = now or utcnow()
        previous = list(self.db[DNS_RECORDS].find({"hostname": hostname}).sort("observed_at", -1).limit(200))
        # Reconstruct the latest snapshot (most recent doc per record).
        latest: dict[tuple[str, str], dict] = {}
        for record in previous:
            key = ((record.get("record_type") or "").upper(), (record.get("value") or "").lower())
            latest.setdefault(key, record)
        old_snapshot = [
            {"record_type": r["record_type"], "value": r["value"], "ttl": r.get("ttl")}
            for r in latest.values()
        ]
        for record in snapshot:
            self.db[DNS_RECORDS].insert_one({
                "hostname": hostname,
                "record_type": (record.get("record_type") or "").upper(),
                "value": record.get("value"),
                "ttl": record.get("ttl"),
                "provider": provider,
                "asset_id": asset_id,
                "observed_at": now,
            })
        changes = history.diff_dns_snapshots(old_snapshot, snapshot)
        if asset_id is not None:
            for event in history.dns_change_events(asset_id, changes, source=provider):
                self.db["asset_events"].insert_one(event)
            # RESOLVES_TO edges for A/AAAA records.
            for record in snapshot:
                if record.get("record_type") in {"A", "AAAA"}:
                    ip_asset = self.engine.upsert_asset("IP", record["value"], now=now, providers=[provider])
                    if ip_asset is not None and asset_id is not None:
                        self.engine.upsert_relationship(asset_id, ip_asset["_id"], REL_RESOLVES_TO,
                                                        evidence=f"{hostname} {record['record_type']} {record['value']}",
                                                        provider=provider, now=now)
        return changes

    def scan_certificate_expiry(self, *, days: int = 30, now=None) -> int:
        """Emit CERTIFICATE_EXPIRING for certs expiring within ``days``."""
        now = now or utcnow()
        horizon = now + timedelta(days=days)
        expiring = list(self.db[CERTIFICATES].find({"valid_to": {"$gte": now, "$lte": horizon}}))
        for cert in expiring:
            for asset_id in cert.get("asset_ids") or []:
                self.db["asset_events"].insert_one(history.make_event(
                    EVENT_CERT_EXPIRING, asset_id, new={"fingerprint": cert.get("fingerprint"),
                                                        "valid_to": cert.get("valid_to")}, source="certificate-monitor"))
        return len(expiring)

    def ingest_certificate(self, observation, asset_id=None, now=None) -> dict | None:
        """Upsert a certificate observation (deduplicated on fingerprint)."""
        now = now or utcnow()
        meta = observation.metadata or {}
        asset = self.engine.upsert_asset("CERTIFICATE", observation.value, now=now,
                                         confidence=observation.confidence, metadata=meta,
                                         providers=[observation.provider])
        if asset is None:
            return None
        self.engine.record_observation(asset["_id"], observation, now=now)
        update = {
            "$setOnInsert": {"fingerprint": observation.value, "first_seen": now},
            "$set": {"common_name": meta.get("common_name"), "sans": meta.get("sans") or [],
                     "issuer": meta.get("issuer"), "serial_number": meta.get("serial_number"),
                     "valid_from": meta.get("valid_from"), "valid_to": meta.get("valid_to"),
                     "last_seen": now},
        }
        if asset_id is not None:
            update["$addToSet"] = {"asset_ids": asset_id}
        self.db[CERTIFICATES].update_one({"fingerprint": observation.value}, update, upsert=True)
        if asset_id is not None:
            self.engine.upsert_relationship(asset_id, asset["_id"], REL_USES_CERTIFICATE,
                                            evidence=f"certificate {observation.value[:16]}…",
                                            provider=observation.provider, now=now)
        return asset

    def ingest_technology(self, observation, asset_id, now=None) -> dict | None:
        """Upsert a technology observation for one asset."""
        now = now or utcnow()
        meta = observation.metadata or {}
        asset = self.engine.upsert_asset("TECHNOLOGY", observation.value, now=now,
                                         confidence=observation.confidence, metadata=meta,
                                         providers=[observation.provider])
        if asset is None:
            return None
        self.db[TECHNOLOGIES].update_one(
            {"asset_id": asset_id, "name": observation.value.lower(), "version": meta.get("version") or ""},
            {
                "$setOnInsert": {"asset_id": asset_id, "name": observation.value.lower(),
                                 "first_seen": now},
                "$set": {"category": meta.get("category"), "version": meta.get("version"),
                         "detection_method": meta.get("detection_method"), "evidence": meta.get("evidence"),
                         "confidence": float(observation.confidence), "last_seen": now},
            },
            upsert=True,
        )
        return asset
