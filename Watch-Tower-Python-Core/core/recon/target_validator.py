"""Target normalization and validation helpers (fail-closed)."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from core.asset_intelligence import normalizer as an

METADATA_ENDPOINTS = {"169.254.169.254", "fd00:ec2::254", "100.100.100.200"}


def normalize_host(value) -> str | None:
    return an.normalize_hostname(value, allow_wildcard=False)


def normalize_url_target(value) -> dict | None:
    parsed = an.normalize_url(value)
    if not parsed:
        return None
    return parsed


def is_public_ip(value: str) -> bool:
    try:
        addr = ipaddress.ip_address(str(value).strip())
    except ValueError:
        return False
    if str(addr) in METADATA_ENDPOINTS:
        return False
    return not an.is_private_or_reserved(str(addr))


def all_public_ips(ips) -> bool:
    ips = list(ips or [])
    return bool(ips) and all(is_public_ip(ip) for ip in ips)


def split_url(url: str) -> dict | None:
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"}:
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    return {"scheme": parsed.scheme, "host": host, "port": port,
            "path": parsed.path or "/", "query": parsed.query, "fragment": ""}
