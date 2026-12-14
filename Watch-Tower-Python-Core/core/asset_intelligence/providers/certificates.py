"""Certificate Transparency intelligence (crt.sh full records).

crt.sh returns issuer, common name, SANs, validity window and serial
number. It does not return a fingerprint, so the certificate identity
is ``SHA256(issuer|serial|not_before)`` when no fingerprint is
available; Cert Spotter rows carry a fingerprint and use it directly.
Certificates are deduplicated on that identity.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from time import monotonic

import requests

from core.asset_intelligence import normalizer
from core.asset_intelligence.models import Observation
from core.asset_intelligence.providers.base import DiscoveryProvider, ProviderError
from core.asset_intelligence.security import validate_provider_url

log = logging.getLogger(__name__)
_CT_URL = "https://crt.sh/"
_MAX_BYTES = 16 * 1024 * 1024


def certificate_identity(issuer: str | None, serial: str | None, not_before: str | None,
                         fingerprint: str | None = None) -> str | None:
    """Stable certificate identity (fingerprint preferred)."""
    if fingerprint:
        normalized = normalizer.normalize_certificate_fingerprint(fingerprint)
        if normalized:
            return normalized
    if not issuer or not serial:
        return None
    raw = f"{issuer.strip().lower()}|{serial.strip().lower()}|{(not_before or '').strip()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _parse_datetime(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


class CrtShCertificateProvider(DiscoveryProvider):
    """Full certificate records from the crt.sh index (passive)."""

    name = "crtsh-certificates"
    timeout = 45
    max_retries = 1

    def discover(self, target: str, context: dict) -> list[Observation]:
        root = normalizer.normalize_hostname(target)
        if not root:
            raise ProviderError("invalid target")
        rows = self._fetch(root)
        observations: list[Observation] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            sans = sorted({
                normalizer.normalize_hostname(name, allow_wildcard=True)
                for name in str(row.get("name_value") or "").splitlines()
                if normalizer.normalize_hostname(name.strip(), allow_wildcard=True)
            })
            issuer = row.get("issuer_name") if isinstance(row.get("issuer_name"), str) else None
            serial = str(row.get("serial_number")) if row.get("serial_number") is not None else None
            not_before = row.get("not_before") if isinstance(row.get("not_before"), str) else None
            identity = certificate_identity(issuer, serial, not_before)
            if not identity:
                continue
            observations.append(Observation(
                provider=self.name, asset_type="CERTIFICATE", value=identity, confidence=0.95,
                metadata={
                    "common_name": row.get("common_name"),
                    "sans": sans,
                    "issuer": issuer,
                    "serial_number": serial,
                    "valid_from": _parse_datetime(not_before),
                    "valid_to": _parse_datetime(row.get("not_after")),
                    "root": root,
                },
            ))
        return observations

    def _fetch(self, root: str) -> list:
        url = validate_provider_url(_CT_URL)
        deadline = monotonic() + self.timeout
        payload = bytearray()
        try:
            with requests.get(url, params={"q": f"%.{root}", "output": "json"},
                              timeout=(min(self.timeout, 10), self.timeout), stream=True,
                              allow_redirects=False) as response:
                if response.status_code != 200:
                    raise ProviderError(f"HTTP {response.status_code}")
                for chunk in response.iter_content(65536):
                    if monotonic() > deadline:
                        raise ProviderError("timed out")
                    if len(payload) + len(chunk) > _MAX_BYTES:
                        raise ProviderError("response exceeded size limit")
                    payload.extend(chunk)
        except requests.RequestException as exc:
            raise ProviderError("request failed") from exc
        try:
            rows = json.loads(payload)
        except ValueError as exc:
            raise ProviderError("invalid certificate index response") from exc
        if not isinstance(rows, list):
            raise ProviderError("invalid certificate index response")
        return rows
