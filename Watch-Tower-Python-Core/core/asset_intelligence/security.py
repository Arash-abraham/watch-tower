"""Authorization and SSRF safeguards for active operations.

Passive discovery (third-party indexes, certificate transparency,
RDAP) never contacts the target itself. Anything that resolves or
fetches the target (DNS monitoring, HTTP observation) must pass
:func:`require_active_authorization` first: the asset must be
explicitly ``IN_SCOPE`` for the program in question.
"""

from __future__ import annotations

import ipaddress
import logging
from urllib.parse import urlsplit

from core.asset_intelligence import normalizer

log = logging.getLogger(__name__)

# Hosts that provider HTTP clients may contact. Everything else is
# rejected so a compromised/malicious provider response cannot turn
# the collector into an SSRF oracle.
ALLOWED_PROVIDER_HOSTS = frozenset(
    {
        "crt.sh",
        "index.commoncrawl.org",
        "api.securitytrails.com",
        "api.dnsdb.info",
        "urlscan.io",
        "dns.projectdiscovery.io",
        "api.certspotter.com",
        "www.virustotal.com",
        "rdap.db.ripe.net",
        "rdap.verisign.com",
        "rdap.org",
        "ipwho.is",
    }
)


class AuthorizationError(PermissionError):
    """Raised when an active operation lacks scope authorization."""


def require_active_authorization(scope_status: str, *, asset: str = "") -> None:
    """Raise unless ``scope_status`` is exactly ``IN_SCOPE``."""
    if scope_status != "IN_SCOPE":
        raise AuthorizationError(
            f"active operation denied for {asset or 'asset'}: scope status is {scope_status!r}, "
            "only IN_SCOPE assets may be actively probed"
        )


def validate_provider_url(url: str) -> str:
    """Validate a provider URL against the allowlist (SSRF guard)."""
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise ValueError(f"invalid provider URL: {exc}") from exc
    if parsed.scheme not in {"https"}:
        raise ValueError("provider URLs must use https")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_PROVIDER_HOSTS:
        raise ValueError(f"provider host not allowlisted: {host!r}")
    if parsed.username or parsed.password:
        raise ValueError("provider URLs must not contain credentials")
    # Literal IPs must be public (defense in depth; allowlist already
    # restricts to known hosts, but never resolve private literals).
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None
    if addr is not None and normalizer.is_private_or_reserved(str(addr)):
        raise ValueError("provider URL must not use a private/reserved address")
    return url


def sanitize_text(value, *, max_length: int = 2000) -> str:
    """Strip control characters and cap length for provider data."""
    if not isinstance(value, str):
        value = "" if value is None else str(value)
    cleaned = "".join(ch for ch in value if ch == "\n" or ch == "\t" or ord(ch) >= 32)
    return cleaned.strip()[:max_length]
