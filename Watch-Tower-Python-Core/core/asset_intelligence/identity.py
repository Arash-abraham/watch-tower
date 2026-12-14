"""Stable asset identity and deduplication.

Identity is ``asset_type + canonical_value``. Domain, IP, service and
certificate identities are independent: the same string in two types
is two assets. MongoDB enforces this with a unique index on
``(asset_type, canonical_value)`` (see :mod:`core.asset_intelligence.store`).
"""

from __future__ import annotations

from core.asset_intelligence import normalizer
from core.asset_intelligence.models import ASSET_TYPES


def classify_asset_type(value) -> str | None:
    """Best-effort asset type for a raw provider value.

    Returns ``None`` when the value cannot be classified safely.
    """
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if normalizer.normalize_asn(raw) and raw.upper().startswith("AS"):
        return "ASN"
    if normalizer.normalize_ip(raw):
        return "IP"
    if raw.lower().startswith(("http://", "https://")):
        return "URL"
    if normalizer.normalize_hostname(raw, allow_wildcard=True):
        host = normalizer.normalize_hostname(raw, allow_wildcard=True)
        bare = host[2:] if host.startswith("*.") else host
        reg = normalizer.registrable_domain(bare)
        return "DOMAIN" if bare == reg else "SUBDOMAIN"
    if normalizer.normalize_certificate_fingerprint(raw):
        return "CERTIFICATE"
    return None


def canonical_value(asset_type: str, value) -> str | None:
    """Canonical stored value for ``(asset_type, value)`` or ``None``."""
    if asset_type not in ASSET_TYPES:
        return None
    if asset_type in {"DOMAIN", "SUBDOMAIN"}:
        return normalizer.normalize_hostname(value, allow_wildcard=True)
    if asset_type == "IP":
        return normalizer.normalize_ip(value)
    if asset_type == "ASN":
        return normalizer.normalize_asn(value)
    if asset_type == "CERTIFICATE":
        return normalizer.normalize_certificate_fingerprint(value)
    if asset_type == "URL":
        parsed = normalizer.normalize_url(value)
        if not parsed:
            return None
        return f"{parsed['scheme']}://{parsed['host']}:{parsed['port']}{parsed['path']}"
    if asset_type == "SERVICE":
        if isinstance(value, dict):
            return normalizer.normalize_service(
                value.get("host"), value.get("port"), value.get("protocol", "tcp")
            )
        return normalizer.normalize_service(value)
    if asset_type == "TECHNOLOGY":
        name = normalizer.normalize_technology_name(value)
        return name.lower() if name else None
    if asset_type in {"CLOUD_PROVIDER", "DISCOVERY_SOURCE"}:
        if not isinstance(value, str):
            return None
        name = value.strip().lower()
        return name or None
    return None


def canonical_identity(asset_type: str, value) -> str | None:
    """``TYPE:value`` identity string, or ``None`` when unnormalizable."""
    canonical = canonical_value(asset_type, value)
    if canonical is None:
        return None
    return f"{asset_type}:{canonical}"


def display_value(asset_type: str, canonical: str | None) -> str | None:
    if not canonical:
        return None
    if asset_type in {"DOMAIN", "SUBDOMAIN"}:
        return normalizer.display_hostname(canonical)
    return canonical
