"""Common fingerprint-provider interface.

Every provider gets the same operational guarantees: configuration
validation, timeouts, bounded retries, rate limiting, health
reporting, structured logging and error isolation (one failing
provider never stops the others — the engine catches
``FingerprintProviderError`` per provider).
"""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod

from core.technology_intelligence.models import Detection

log = logging.getLogger(__name__)


class FingerprintProviderError(Exception):
    """Provider failure with an operator-safe reason."""


class FingerprintProvider(ABC):
    name: str = "base"
    version: str = "1.0"
    supported_categories: tuple = ()
    match_types: tuple = ()
    timeout: int = 10
    max_retries: int = 1
    rate_limit_per_minute: int = 120
    _last_call: float = 0.0

    def __init__(self, signature_engine=None):
        self.signature_engine = signature_engine

    # -- interface -------------------------------------------------------
    @abstractmethod
    def detect(self, target: str, context: dict) -> list[Detection]:
        """Return normalized detections for one target."""

    def validate_configuration(self) -> None:
        """Raise FingerprintProviderError when misconfigured."""
        if self.signature_engine is None:
            raise FingerprintProviderError(f"{self.name}: no signature engine configured")

    def get_provider_name(self) -> str:
        return self.name

    def get_provider_version(self) -> str:
        return self.version

    def get_supported_categories(self) -> tuple:
        return self.supported_categories

    def normalize_result(self, raw_matches: list[dict], *, method: str,
                         host: str = "") -> list[Detection]:
        """Convert signature-engine matches into Detection objects."""
        detections = []
        for match in raw_matches:
            evidence = dict(match["evidence"])
            if host:
                evidence["source"] = f"{host} — {evidence.get('source', '')}"
            detections.append(Detection(
                technology=match["technology"],
                category=match["category"],
                version=match["version"],
                version_precision=match["version_precision"],
                confidence=match["confidence_weight"],
                evidence=[evidence],
                detection_method=method,
                provider=self.name,
                signature_ids=[match["signature_id"]],
                auth_kind=match.get("auth_kind"),
            ))
        return detections

    def get_status(self) -> dict:
        try:
            self.validate_configuration()
            return {"provider": self.name, "version": self.version,
                    "configured": True, "available": True, "detail": ""}
        except FingerprintProviderError as exc:
            return {"provider": self.name, "version": self.version,
                    "configured": False, "available": False, "detail": str(exc)}

    # -- execution wrapper -------------------------------------------------
    def _respect_rate_limit(self) -> None:
        if self.rate_limit_per_minute <= 0:
            return
        interval = 60.0 / self.rate_limit_per_minute
        elapsed = time.monotonic() - self._last_call
        if elapsed < interval:
            time.sleep(interval - elapsed)
        self._last_call = time.monotonic()

    def execute(self, target: str, context: dict | None = None) -> list[Detection]:
        """Run detection with validation, retries and rate limiting."""
        context = context or {}
        self.validate_configuration()
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                self._respect_rate_limit()
                detections = self.detect(target, context)
                log.debug("provider=%s target=%s detections=%d attempt=%d",
                          self.name, target, len(detections), attempt)
                return detections
            except FingerprintProviderError:
                raise
            except Exception as exc:  # noqa: BLE001 - isolate provider faults
                last_error = exc
                log.warning("provider=%s target=%s attempt=%d failed: %s",
                            self.name, target, attempt, exc)
                time.sleep(min(2 ** attempt * 0.1, 2.0))
        raise FingerprintProviderError(f"{self.name} failed for {target}: {last_error}")
