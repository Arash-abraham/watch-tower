"""Provider registry: name -> provider instance."""

from __future__ import annotations

from core.asset_intelligence.providers.base import DiscoveryProvider
from core.asset_intelligence.providers.certificates import CrtShCertificateProvider
from core.asset_intelligence.providers.dns import DnsResolverProvider
from core.asset_intelligence.providers.ip_asn import IpAsnProvider
from core.asset_intelligence.providers.subdomains import (
    AmassProvider,
    CertificateTransparencyProvider,
    FindomainProvider,
    SubfinderProvider,
    ThirdPartyIndexProvider,
)
from core.asset_intelligence.providers.technology import TechnologyProvider


class ProviderRegistry:
    def __init__(self):
        self._providers: dict[str, DiscoveryProvider] = {}

    def register(self, provider: DiscoveryProvider) -> None:
        self._providers[provider.get_provider_name()] = provider

    def get(self, name: str) -> DiscoveryProvider | None:
        return self._providers.get(name)

    def names(self) -> list[str]:
        return sorted(self._providers)

    def statuses(self) -> list[dict]:
        return [
            {"provider": p.get_provider_name(), "configured": s.configured, "available": s.available, "detail": s.detail}
            for p in self._providers.values()
            for s in [p.get_provider_status()]
        ]


def default_registry() -> ProviderRegistry:
    registry = ProviderRegistry()
    for provider in (
        SubfinderProvider(),
        AmassProvider(),
        FindomainProvider(),
        CertificateTransparencyProvider(),
        CrtShCertificateProvider(),
        DnsResolverProvider(),
        IpAsnProvider(),
        TechnologyProvider(),
    ):
        registry.register(provider)
    for provider_id in ("commoncrawl", "securitytrails", "dnsdb", "urlscan", "chaos", "certspotter", "virustotal"):
        registry.register(ThirdPartyIndexProvider(provider_id))
    return registry
