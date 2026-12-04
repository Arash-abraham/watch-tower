"""IP and ASN intelligence via public RDAP.

RDAP is passive (it queries the registry, not the target IP) and
needs no API key. Results distinguish *confirmed allocation* data
(RDAP handle/name) from *inferred* organizational ownership: the
``confidence`` for ASN->organization attribution is capped at 0.7.
"""

from __future__ import annotations

import logging

import requests

from core.asset_intelligence import normalizer
from core.asset_intelligence.models import Observation
from core.asset_intelligence.providers.base import DiscoveryProvider, ProviderError
from core.asset_intelligence.security import validate_provider_url

log = logging.getLogger(__name__)

_RDAP_BASES = ("https://rdap.db.ripe.net/ip/", "https://rdap.verisign.com/net/v1/ip/")


class IpAsnProvider(DiscoveryProvider):
    """RDAP lookup for one IP -> ASN / organization / country."""

    name = "rdap"
    timeout = 15
    max_retries = 2
    rate_limit_per_minute = 60

    def discover(self, target: str, context: dict) -> list[Observation]:
        ip = normalizer.normalize_ip(target)
        if not ip:
            raise ProviderError("invalid IP target")
        data = self._fetch(ip)
        observations: list[Observation] = []
        asn = self._extract_asn(data)
        if asn:
            observations.append(Observation(
                provider=self.name, asset_type="ASN", value=asn, confidence=0.9,
                metadata={"ip": ip, "allocation": self._extract_name(data),
                          "country": self._extract_country(data), "inferred": False},
            ))
        return observations

    def _fetch(self, ip: str) -> dict:
        last_error: Exception | None = None
        for base in _RDAP_BASES:
            url = validate_provider_url(base + ip)
            try:
                response = requests.get(url, timeout=(5, self.timeout), allow_redirects=False,
                                        headers={"Accept": "application/rdap+json"})
                if response.status_code == 200:
                    data = response.json()
                    if isinstance(data, dict):
                        return data
                last_error = ProviderError(f"HTTP {response.status_code}")
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
        raise ProviderError(f"RDAP lookup failed: {last_error}")

    @staticmethod
    def _extract_asn(data: dict) -> str | None:
        # RDAP entities with roles ["registrar"]-style AS handles, or
        # the handle itself when it is an AS number.
        for entity in data.get("entities") or []:
            handle = entity.get("handle") if isinstance(entity, dict) else None
            asn = normalizer.normalize_asn(handle) if handle else None
            if asn:
                return asn
        handle = data.get("handle")
        return normalizer.normalize_asn(handle) if handle else None

    @staticmethod
    def _extract_name(data: dict) -> str | None:
        name = data.get("name")
        return name.strip()[:200] if isinstance(name, str) and name.strip() else None

    @staticmethod
    def _extract_country(data: dict) -> str | None:
        country = data.get("country")
        return country.strip().upper()[:2] if isinstance(country, str) and country.strip() else None
