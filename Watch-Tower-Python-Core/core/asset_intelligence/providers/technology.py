"""Passive technology observations.

This provider never fetches anything itself. It classifies
technology from headers/HTML that were already collected through an
authorized observation (e.g. a scope-authorized HTTP check or a
public dataset). Active fingerprinting is intentionally absent.
"""

from __future__ import annotations

from core.asset_intelligence.classifier import classify_technology
from core.asset_intelligence.models import Observation
from core.asset_intelligence.providers.base import DiscoveryProvider


class TechnologyProvider(DiscoveryProvider):
    """Classify technology from supplied passive signals."""

    name = "technology"
    timeout = 5
    max_retries = 0

    def discover(self, target: str, context: dict) -> list[Observation]:
        headers = context.get("headers") or {}
        html = context.get("html") or ""
        if not headers and not html:
            return []
        observations = []
        for item in classify_technology(headers, html):
            observations.append(Observation(
                provider=self.name, asset_type="TECHNOLOGY", value=item["name"], confidence=item["confidence"],
                metadata={"category": item["category"], "version": item["version"],
                          "detection_method": item["detection_method"], "evidence": item["evidence"],
                          "host": target},
            ))
        return observations
