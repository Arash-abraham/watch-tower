"""TLS intelligence integrated with Module 01 certificate data.

Reads the existing ``certificates`` collection — it never creates
duplicate certificate records. Each detection links back to the
certificate identity (fingerprint) and the asset it was observed on.
"""

from __future__ import annotations

from core.asset_intelligence.store import CERTIFICATES
from core.fingerprinting.providers.base import FingerprintProvider, FingerprintProviderError
from core.technology_intelligence.models import MATCH_TLS_ATTRIBUTE, METHOD_PASSIVE
from core.technology_intelligence.taxonomy import CATEGORY_CDN_EDGE, CATEGORY_CLOUD_PLATFORM


class TlsMetadataProvider(FingerprintProvider):
    name = "tls-metadata"
    version = "1.0"
    supported_categories = (CATEGORY_CDN_EDGE, CATEGORY_CLOUD_PLATFORM)
    match_types = (MATCH_TLS_ATTRIBUTE,)

    def __init__(self, signature_engine=None, db=None):
        super().__init__(signature_engine)
        self.db = db

    def validate_configuration(self) -> None:
        super().validate_configuration()
        if self.db is None:
            raise FingerprintProviderError(f"{self.name}: no database handle configured")

    def detect(self, target: str, context: dict):
        asset_id = context.get("asset_id")
        hostname = (target or "").lower()
        query = {"$or": [{"common_name": hostname}, {"sans": hostname}]}
        if asset_id is not None:
            query = {"$or": query["$or"] + [{"asset_ids": asset_id}]}
        detections = []
        for cert in self.db[CERTIFICATES].find(query).limit(20):
            signals = {"tls": {
                "issuer": cert.get("issuer"),
                "subject": cert.get("common_name"),
                "sans": cert.get("sans") or [],
            }}
            matches = self.signature_engine.match(signals, match_types=self.match_types)
            for match in matches:
                # Link the observation to the certificate identity.
                match["evidence"]["source"] += f" (certificate {str(cert.get('fingerprint'))[:16]}…)"
            detections.extend(self.normalize_result(matches, method=METHOD_PASSIVE, host=hostname))
        return detections
