"""DNS intelligence: snapshots and change detection.

Resolution is an active operation (it contacts authoritative DNS for
the target). It is therefore gated: the caller must pass
``context["allow_active"] = True`` and ``context["scope_status"] =
"IN_SCOPE"``. Passive DNS history comes from third-party providers
instead (see :mod:`core.discovery_sources`).
"""

from __future__ import annotations

import logging

from core.asset_intelligence import normalizer
from core.asset_intelligence.models import DNS_RECORD_TYPES, Observation
from core.asset_intelligence.providers.base import DiscoveryProvider, ProviderError
from core.asset_intelligence.security import require_active_authorization

log = logging.getLogger(__name__)


class DnsResolverProvider(DiscoveryProvider):
    """Resolve A/AAAA/CNAME/MX/NS/TXT/SOA/CAA via dnspython."""

    name = "dns"
    timeout = 15
    max_retries = 1
    rate_limit_per_minute = 120

    def discover(self, target: str, context: dict) -> list[Observation]:
        host = normalizer.normalize_hostname(target)
        if not host:
            raise ProviderError("invalid target")
        if not context.get("allow_active"):
            raise ProviderError("DNS resolution requires allow_active=True (scope-authorized targets only)")
        require_active_authorization(context.get("scope_status", "UNKNOWN"), asset=host)
        try:
            import dns.resolver
            import dns.exception
        except ImportError as exc:
            raise ProviderError("dnspython is not installed") from exc

        resolver = dns.resolver.Resolver()
        resolver.timeout = min(self.timeout, 10)
        resolver.lifetime = self.timeout
        observations: list[Observation] = []
        for rtype in DNS_RECORD_TYPES:
            try:
                answers = resolver.resolve(host, rtype, raise_on_no_answer=False)
            except dns.exception.DNSException as exc:
                log.debug("dns %s %s failed: %s", host, rtype, exc)
                continue
            for answer in answers:
                value = normalizer.normalize_dns_value(rtype, answer.to_text())
                if value is None:
                    continue
                observations.append(Observation(
                    provider=self.name, asset_type="IP" if rtype in {"A", "AAAA"} else "DOMAIN",
                    value=value, confidence=1.0,
                    metadata={"record_type": rtype, "hostname": host, "ttl": int(answer.ttl)},
                ))
        return observations


def snapshot_from_observations(observations: list[Observation], hostname: str) -> list[dict]:
    """Build a DNS snapshot list from resolver observations."""
    snapshot = []
    for obs in observations:
        if obs.metadata.get("hostname") != hostname:
            continue
        snapshot.append({
            "record_type": obs.metadata.get("record_type"),
            "value": obs.value,
            "ttl": obs.metadata.get("ttl"),
            "provider": obs.provider,
        })
    return snapshot
