"""Target validation for active fingerprinting.

Defence layers, in order:

1. scope authorization — only IN_SCOPE assets may be touched
   (``core.asset_intelligence.security.require_active_authorization``
   with Module 02's evaluator as the source of truth);
2. URL validation — http/https only, no credentials, sane ports;
3. private-network protection — the hostname is resolved *before*
   the request and every resolved address must be public;
4. DNS-rebinding mitigation — resolution happens immediately before
   the request, the resolved set is pinned to the fetch, and the
   peer address is re-checked after connect when the transport
   exposes it;
5. redirect control — redirects are never followed automatically;
   each destination is re-validated AND re-authorized.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
from urllib.parse import urljoin, urlsplit

from core.asset_intelligence import normalizer

log = logging.getLogger(__name__)

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {80, 443, 8080, 8443}
MAX_URL_LENGTH = 2048


class TargetValidationError(ValueError):
    """Raised when a fingerprint target fails validation."""


def default_resolver(hostname: str) -> list[str]:
    """Resolve A/AAAA addresses; raises TargetValidationError."""
    try:
        infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise TargetValidationError(f"cannot resolve {hostname!r}: {exc}") from exc
    return sorted({info[4][0] for info in infos})


def validate_fingerprint_target(url: str, *, resolver=None, resolve: bool = True) -> dict:
    """Validate one target URL. Returns the pinned validation result.

    ``{"url", "hostname", "port", "scheme", "addresses"}`` — the
    caller must use the returned (pinned) addresses for the fetch it
    is about to make, not a later re-resolution.
    """
    if not url or len(url) > MAX_URL_LENGTH:
        raise TargetValidationError("target URL missing or too long")
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise TargetValidationError(f"invalid URL: {exc}") from exc
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise TargetValidationError(f"scheme {parsed.scheme!r} not allowed (http/https only)")
    if parsed.username or parsed.password:
        raise TargetValidationError("URLs with credentials are not allowed")
    hostname = (parsed.hostname or "").strip(".").lower()
    if not hostname:
        raise TargetValidationError("URL has no hostname")
    try:
        port = parsed.port
    except ValueError as exc:
        raise TargetValidationError(f"invalid port: {exc}") from exc
    port = port or (443 if parsed.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise TargetValidationError(f"port {port} not allowed")

    # Literal IP targets: must be public.
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        if normalizer.is_private_or_reserved(str(literal)):
            raise TargetValidationError(f"literal address {hostname} is private/reserved")
        addresses = [str(literal)]
    elif resolve:
        resolver = resolver or default_resolver
        addresses = resolver(hostname)
        if not addresses:
            raise TargetValidationError(f"{hostname!r} did not resolve to any address")
        for address in addresses:
            if normalizer.is_private_or_reserved(address):
                raise TargetValidationError(
                    f"{hostname!r} resolves to private/reserved address {address} — refusing "
                    "(SSRF / DNS-rebinding protection)")
    else:
        addresses = []

    return {"url": url, "hostname": hostname, "port": port,
            "scheme": parsed.scheme, "addresses": addresses}


def validate_redirect(base_url: str, location: str, *, resolver=None,
                      authorize=None) -> dict:
    """Validate one redirect hop.

    The destination is resolved against the base URL, fully
    re-validated (scheme, port, private networks) and — when an
    ``authorize(hostname)`` callback is supplied — re-authorized
    against program scope. A redirect to an unauthorized destination
    is followed by nobody.
    """
    if not location:
        raise TargetValidationError("redirect without Location header")
    absolute = urljoin(base_url, location.strip())
    result = validate_fingerprint_target(absolute, resolver=resolver)
    if authorize is not None:
        authorize(result["hostname"])
    return result


def verify_peer(sock_getpeername, pinned_addresses: list[str]) -> None:
    """Post-connect re-check of the peer address when available."""
    try:
        peer = sock_getpeername()
    except OSError:  # pragma: no cover - socket already closed
        return
    address = peer[0] if isinstance(peer, tuple) else str(peer)
    if normalizer.is_private_or_reserved(address) or (
            pinned_addresses and address not in pinned_addresses):
        raise TargetValidationError(
            f"connection peer {address} is outside the validated address set "
            "(possible DNS rebinding)")
