"""Modular discovery providers.

Every provider implements :class:`DiscoveryProvider`. Providers are
passive by default; anything that contacts the target requires the
caller to pass ``context["allow_active"] = True`` *and* an
``IN_SCOPE`` classification (enforced by the DNS provider).
"""

from core.asset_intelligence.providers.base import DiscoveryProvider, ProviderError, ProviderStatus
from core.asset_intelligence.providers.registry import ProviderRegistry, default_registry

__all__ = ["DiscoveryProvider", "ProviderError", "ProviderStatus", "ProviderRegistry", "default_registry"]
