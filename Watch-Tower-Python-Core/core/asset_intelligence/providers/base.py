"""Common provider interface with timeouts, retries and rate limits."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

from core.asset_intelligence.models import Observation

log = logging.getLogger(__name__)


class ProviderError(Exception):
    """Provider failure with a safe, operator-facing reason."""


@dataclass
class ProviderStatus:
    name: str
    configured: bool
    available: bool
    detail: str = ""


class DiscoveryProvider(ABC):
    """Base class for all discovery providers.

    Subclasses implement :meth:`discover` and
    :meth:`validate_configuration`. :meth:`execute` wraps discovery
    with retry/backoff and rate limiting so every provider gets the
    same operational guarantees.
    """

    name: str = "base"
    timeout: int = 45
    max_retries: int = 2
    rate_limit_per_minute: int = 60
    _last_call: float = 0.0

    @abstractmethod
    def discover(self, target: str, context: dict) -> list[Observation]:
        """Return normalized observations for ``target`` (a root domain)."""

    def validate_configuration(self) -> None:
        """Raise :class:`ProviderError` when misconfigured."""

    def normalize_result(self, raw) -> list[Observation]:
        """Convert a raw provider payload into observations."""
        return list(raw) if isinstance(raw, list) else []

    def get_provider_name(self) -> str:
        return self.name

    def get_provider_status(self) -> ProviderStatus:
        try:
            self.validate_configuration()
            return ProviderStatus(name=self.name, configured=True, available=True)
        except ProviderError as exc:
            return ProviderStatus(name=self.name, configured=False, available=False, detail=str(exc))

    def _respect_rate_limit(self) -> None:
        if self.rate_limit_per_minute <= 0:
            return
        interval = 60.0 / self.rate_limit_per_minute
        elapsed = time.monotonic() - self._last_call
        if elapsed < interval:
            time.sleep(interval - elapsed)
        self._last_call = time.monotonic()

    def execute(self, target: str, context: dict | None = None) -> list[Observation]:
        """Run discovery with retries. Raises ProviderError on failure."""
        context = context or {}
        self.validate_configuration()
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                self._respect_rate_limit()
                return self.discover(target, context)
            except ProviderError as exc:
                last_error = exc
                log.warning("provider %s attempt %d failed for %s: %s", self.name, attempt + 1, target, exc)
                if attempt < self.max_retries:
                    time.sleep(min(2 ** attempt, 8))
        raise ProviderError(str(last_error) if last_error else "provider failed")
