"""Central normalization pipeline for every discovery provider.

Every provider may return a different shape (``API.EXAMPLE.COM.``,
``https://api.example.com``, ``api.example.com:443`` ...). All values
pass through this module before they reach MongoDB so that identity
and deduplication are stable across providers.

Rules:
* hostnames are lower-cased, trailing dots removed, IDNA/punycode
  handled, labels validated;
* IPs are canonicalized with :mod:`ipaddress` (IPv6 compressed);
* URLs are decomposed into host/port/path, never stored raw as identity;
* invalid values return ``None`` and are rejected, never stored.
"""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST_RE = re.compile(rf"{_LABEL}(?:\.{_LABEL})+\Z", re.ASCII)
_SINGLE_LABEL_RE = re.compile(rf"{_LABEL}\Z", re.ASCII)
_FINGERPRINT_RE = re.compile(r"[0-9a-f]{40,64}\Z", re.ASCII)
_ASN_RE = re.compile(r"(?:AS)?(\d{1,10})\Z", re.IGNORECASE | re.ASCII)


# ---------------------------------------------------------------------------
# Hostnames / domains
# ---------------------------------------------------------------------------


def _idna_to_ascii(host: str) -> str | None:
    """Encode a (possibly unicode) hostname to punycode ASCII."""
    try:
        return host.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        return None


def _idna_to_unicode(host: str) -> str:
    try:
        return host.encode("ascii").decode("idna")
    except (UnicodeError, ValueError):
        return host


def normalize_hostname(value, *, allow_url: bool = True, allow_wildcard: bool = False) -> str | None:
    """Return the canonical ASCII hostname or ``None`` when invalid.

    Accepts ``https://api.example.com/path``, ``api.example.com:443``
    and ``API.EXAMPLE.COM.``. Rejects IPs, prose, paths and patterns
    (unless ``allow_wildcard`` and the value is ``*.example.com``).
    """
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None

    wildcard = False
    if raw.startswith("*."):
        if not allow_wildcard:
            return None
        wildcard = True
        raw = raw[2:]

    if allow_url and raw.lower().startswith(("http://", "https://")):
        try:
            parsed = urlsplit(raw)
            if parsed.username or parsed.password or not parsed.hostname:
                return None
            raw = parsed.hostname
        except ValueError:
            return None
    elif "://" in raw or "/" in raw or "\\" in raw or " " in raw or "_" in raw:
        # Bare paths / prose / underscores are not hostnames.
        return None

    # Strip a trailing port (host:port) — but never an IPv6 literal.
    if raw.count(":") == 1:
        host_part, _, port_part = raw.partition(":")
        if port_part.isdigit() and 0 < int(port_part) <= 65535:
            raw = host_part
        else:
            return None
    elif ":" in raw:
        return None  # IPv6 literal or malformed

    raw = raw.strip().lower().rstrip(".")
    if not raw or len(raw) > 253:
        return None

    # IDNA: accept unicode input, store punycode ASCII.
    ascii_host = _idna_to_ascii(raw)
    if ascii_host is None:
        return None
    ascii_host = ascii_host.lower()

    if not _HOST_RE.fullmatch(ascii_host):
        return None
    if ascii_host.rsplit(".", 1)[-1].isdigit():
        return None
    # Reject pure IP literals here; they belong to normalize_ip().
    try:
        ipaddress.ip_address(ascii_host)
        return None
    except ValueError:
        pass

    return f"*.{ascii_host}" if wildcard else ascii_host


def display_hostname(ascii_host: str | None) -> str | None:
    """Unicode display form of a stored ASCII hostname."""
    if not ascii_host:
        return None
    if ascii_host.startswith("*."):
        return "*." + _idna_to_unicode(ascii_host[2:])
    return _idna_to_unicode(ascii_host)


def registrable_domain(hostname: str | None) -> str | None:
    """Public-suffix-aware registrable domain (eTLD+1).

    Uses :mod:`tldextract` (bundled Public Suffix List snapshot) when
    available and falls back to the last two labels otherwise. The
    fallback is only a degraded mode; production installs include
    ``tldextract`` (see requirements.txt).
    """
    host = normalize_hostname(hostname, allow_wildcard=True)
    if not host:
        return None
    bare = host[2:] if host.startswith("*.") else host
    try:
        import tldextract

        extracted = tldextract.extract(bare)
        if extracted.domain and extracted.suffix:
            return f"{extracted.domain}.{extracted.suffix}".lower()
        if extracted.suffix and not extracted.domain:
            return bare  # hostname is itself a public suffix
    except Exception:  # noqa: BLE001 - degraded fallback below
        pass
    labels = bare.split(".")
    if len(labels) < 2:
        return bare
    return ".".join(labels[-2:])


def parent_domain(hostname: str | None) -> str | None:
    """Immediate parent hostname (``a.b.example.com`` -> ``b.example.com``)."""
    host = normalize_hostname(hostname, allow_wildcard=True)
    if not host:
        return None
    bare = host[2:] if host.startswith("*.") else host
    labels = bare.split(".")
    if len(labels) < 2:
        return None
    return ".".join(labels[1:])


def is_subdomain_of(host: str | None, domain: str | None) -> bool:
    """True when ``host`` is a strict subdomain of ``domain``."""
    h = normalize_hostname(host, allow_wildcard=True)
    d = normalize_hostname(domain, allow_wildcard=True)
    if not h or not d:
        return False
    h = h[2:] if h.startswith("*.") else h
    d = d[2:] if d.startswith("*.") else d
    return h != d and h.endswith("." + d)


def subdomain_depth(host: str | None, domain: str | None) -> int:
    """Label distance between host and domain (0 when equal)."""
    h = normalize_hostname(host, allow_wildcard=True)
    d = normalize_hostname(domain, allow_wildcard=True)
    if not h or not d:
        return 0
    h = h[2:] if h.startswith("*.") else h
    d = d[2:] if d.startswith("*.") else d
    if h == d:
        return 0
    if not h.endswith("." + d):
        return 0
    return h[: -len(d) - 1].count(".") + 1


# ---------------------------------------------------------------------------
# IP addresses
# ---------------------------------------------------------------------------


def normalize_ip(value) -> str | None:
    """Canonical IPv4/IPv6 string or ``None``. IPv6 is compressed."""
    if isinstance(value, (ipaddress.IPv4Address, ipaddress.IPv6Address)):
        return str(value)
    if not isinstance(value, str):
        return None
    raw = value.strip().strip("[]")
    if not raw:
        return None
    # Strip a port suffix (1.2.3.4:443) but not IPv6 colons.
    if raw.count(":") == 1 and raw.rsplit(":", 1)[-1].isdigit():
        raw = raw.rsplit(":", 1)[0]
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        return None


def ip_version(value: str | None) -> int | None:
    try:
        return ipaddress.ip_address(value).version if value else None
    except ValueError:
        return None


def is_private_or_reserved(value: str | None) -> bool:
    """True for loopback/private/link-local/reserved/multicast addresses."""
    if not value:
        return True
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        return True
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


# ---------------------------------------------------------------------------
# URLs, ports, services
# ---------------------------------------------------------------------------


def normalize_url(value) -> dict | None:
    """Decompose a URL into ``{host, port, scheme, path}`` or ``None``."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"}:
        return None
    if parsed.username or parsed.password:
        return None
    host = normalize_hostname(parsed.hostname or "")
    if not host:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is not None and not (0 < port <= 65535):
        return None
    if port is None:
        port = 443 if parsed.scheme == "https" else 80 if parsed.scheme == "http" else None
    path = parsed.path or "/"
    return {"host": host, "port": port, "scheme": parsed.scheme.lower(), "path": path}


def normalize_port(value) -> int | None:
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None
    return port if 0 < port <= 65535 else None


def normalize_service(host, port=None, protocol: str = "tcp") -> str | None:
    """Canonical service identity ``host:port/proto`` or ``None``."""
    h = normalize_hostname(host)
    if not h:
        h = normalize_ip(host)
    if not h:
        return None
    p = normalize_port(port) if port is not None else None
    proto = (protocol or "tcp").strip().lower()
    if proto not in {"tcp", "udp", "tls", "http", "https"}:
        return None
    return f"{h}:{p}/{proto}" if p else f"{h}/{proto}"


# ---------------------------------------------------------------------------
# ASN, certificates, DNS, technologies
# ---------------------------------------------------------------------------


def normalize_asn(value) -> str | None:
    """Canonical ``AS<number>`` or ``None``."""
    if isinstance(value, int) and not isinstance(value, bool):
        return f"AS{value}" if value > 0 else None
    if not isinstance(value, str):
        return None
    match = _ASN_RE.fullmatch(value.strip())
    if not match:
        return None
    number = int(match.group(1))
    return f"AS{number}" if number > 0 else None


def normalize_certificate_fingerprint(value) -> str | None:
    """Lowercase hex fingerprint without separators, or ``None``."""
    if not isinstance(value, str):
        return None
    raw = re.sub(r"[^0-9a-fA-F]", "", value.strip())
    return raw.lower() if _FINGERPRINT_RE.fullmatch(raw) else None


def normalize_dns_value(record_type: str, value) -> str | None:
    """Canonical DNS rdata string for storage/diffing."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    rtype = (record_type or "").upper()
    if rtype in {"A", "AAAA"}:
        return normalize_ip(raw)
    if rtype in {"CNAME", "NS", "PTR"}:
        return normalize_hostname(raw.rstrip("."))
    if rtype in {"MX", "SRV"}:
        parts = raw.split()
        if len(parts) >= 2:
            host = normalize_hostname(parts[-1].rstrip("."))
            return f"{parts[0]} {host}" if host else None
        return normalize_hostname(raw.rstrip("."))
    # TXT / SOA / CAA / others: collapse whitespace, cap length.
    collapsed = re.sub(r"\s+", " ", raw)
    return collapsed[:4096] or None


def normalize_technology_name(value) -> str | None:
    if not isinstance(value, str):
        return None
    name = re.sub(r"\s+", " ", value.strip())
    return name[:120] if name else None


def normalize_technology_version(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return None
    version = value.strip().lstrip("vV")[:40]
    return version or None
