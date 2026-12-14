"""Provider registry — additional platforms implement the same interface."""

from core.program_intelligence.providers import bugcrowd, hackerone, intigriti, yeswehack
from core.program_intelligence.providers.base import BaseBountyProvider, ProviderError, UNAVAILABLE

_PROVIDERS = {
    provider.source: provider
    for provider in (hackerone.Provider, bugcrowd.Provider, yeswehack.Provider, intigriti.Provider)
}

SUPPORTED_PROVIDERS = tuple(_PROVIDERS)


def get_provider(source: str) -> BaseBountyProvider:
    provider = _PROVIDERS.get((source or "").lower())
    if provider is None:
        raise ProviderError(f"unsupported provider '{source}' (supported: {', '.join(SUPPORTED_PROVIDERS)})")
    return provider()


__all__ = ["BaseBountyProvider", "ProviderError", "UNAVAILABLE", "SUPPORTED_PROVIDERS", "get_provider"]
