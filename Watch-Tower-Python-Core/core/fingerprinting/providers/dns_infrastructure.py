"""DNS & infrastructure correlation (reuses stored observations).

Reads Module 01's ``dns_records`` collection instead of re-querying
DNS. Two honesty rules apply to everything this provider emits:

* shared CDN/cloud infrastructure never proves the program owns the
  IP or service — evidence always says "points at", not "owns";
* a DNS relationship never implies the related host is authorized
  scope — scope authorization stays with the Module 02 evaluator.
"""

from __future__ import annotations

from core.asset_intelligence.classifier import classify_cloud
from core.asset_intelligence.store import DNS_RECORDS
from core.fingerprinting.providers.base import FingerprintProvider, FingerprintProviderError
from core.technology_intelligence.models import (
    Detection, MATCH_DNS_PATTERN, METHOD_PASSIVE, VERSION_UNKNOWN, make_evidence,
)
from core.technology_intelligence.taxonomy import (
    CATEGORY_AUTHENTICATION, CATEGORY_CDN_EDGE, CATEGORY_CLOUD_PLATFORM, CATEGORY_CMS,
)

_CLOUD_LABELS = {
    "aws": "Amazon Web Services", "azure": "Microsoft Azure", "gcp": "Google Cloud",
    "cloudflare": "Cloudflare", "digitalocean": "DigitalOcean", "heroku": "Heroku",
    "vercel": "Vercel", "netlify": "Netlify",
}


class DnsInfrastructureProvider(FingerprintProvider):
    name = "dns-infrastructure"
    version = "1.0"
    supported_categories = (CATEGORY_CDN_EDGE, CATEGORY_CLOUD_PLATFORM,
                            CATEGORY_AUTHENTICATION, CATEGORY_CMS)
    match_types = (MATCH_DNS_PATTERN,)

    def __init__(self, signature_engine=None, db=None):
        super().__init__(signature_engine)
        self.db = db

    def validate_configuration(self) -> None:
        super().validate_configuration()
        if self.db is None:
            raise FingerprintProviderError(f"{self.name}: no database handle configured")

    def _dns_signals(self, hostname: str) -> dict:
        records = {"cname": [], "ns": [], "txt": []}
        for doc in self.db[DNS_RECORDS].find({"hostname": hostname}).limit(200):
            rtype = str(doc.get("record_type") or "").lower()
            if rtype in records:
                records[rtype].append(str(doc.get("value") or ""))
        return records

    def detect(self, target: str, context: dict):
        hostname = (target or "").lower()
        dns = context.get("dns") or self._dns_signals(hostname)
        if not any(dns.values()):
            return []
        matches = self.signature_engine.match({"dns": dns}, match_types=self.match_types)
        detections = self.normalize_result(matches, method=METHOD_PASSIVE, host=hostname)

        # Infrastructure correlation via the existing Module 01
        # classifier (evidence-only, ownership never claimed).
        seen = {d.key() for d in detections}
        for cname in dns.get("cname") or []:
            cloud = classify_cloud(hostname=None, cname=cname)
            if not cloud:
                continue
            label = _CLOUD_LABELS.get(cloud["provider"], cloud["provider"])
            if label.lower() in seen:
                continue
            seen.add(label.lower())
            detections.append(Detection(
                technology=label,
                category=CATEGORY_CLOUD_PLATFORM,
                version=None, version_precision=VERSION_UNKNOWN,
                confidence=min(0.75, float(cloud["confidence"])),
                evidence=[make_evidence(
                    MATCH_DNS_PATTERN,
                    f"{hostname} CNAME {cname}",
                    source=(f"{cloud['evidence']} — shared infrastructure; "
                            "does not prove ownership or scope authorization"),
                )],
                detection_method=METHOD_PASSIVE,
                provider=self.name,
            ))
        return detections
