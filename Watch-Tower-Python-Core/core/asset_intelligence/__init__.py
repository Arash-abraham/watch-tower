"""Advanced Asset Intelligence Engine.

Unified inventory of domains, subdomains, IPs, ASNs, DNS records,
certificates, services, technologies and cloud providers discovered
for authorized Bug Bounty programs.

Design notes
------------
* Passive discovery is the default. Active operations (DNS resolution,
  HTTP observation) require an explicit scope authorization check
  (see :mod:`core.asset_intelligence.security`).
* Asset relationships are intelligence, not authorization: an asset
  linked to an in-scope asset by DNS/ASN/certificate data stays
  ``UNKNOWN`` unless a program scope rule matches it directly.
* History is append-only. Assets are never deleted when they disappear
  from one run; they transition to ``INACTIVE`` after a configurable
  number of missed observations.
"""

from core.asset_intelligence.engine import AssetIntelligenceEngine
from core.asset_intelligence.normalizer import (
    normalize_certificate_fingerprint,
    normalize_hostname,
    normalize_ip,
    normalize_url,
    registrable_domain,
)
from core.asset_intelligence.scope_resolver import ScopeResolver

__all__ = [
    "AssetIntelligenceEngine",
    "ScopeResolver",
    "normalize_certificate_fingerprint",
    "normalize_hostname",
    "normalize_ip",
    "normalize_url",
    "registrable_domain",
]
