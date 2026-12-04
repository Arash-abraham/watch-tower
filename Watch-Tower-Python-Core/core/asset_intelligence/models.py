"""Shared constants and value objects for the Asset Intelligence Engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# ---------------------------------------------------------------------------
# Asset types
# ---------------------------------------------------------------------------

ASSET_TYPES = (
    "DOMAIN",
    "SUBDOMAIN",
    "IP",
    "ASN",
    "CERTIFICATE",
    "SERVICE",
    "TECHNOLOGY",
    "CLOUD_PROVIDER",
    "URL",
    "DISCOVERY_SOURCE",
)

# ---------------------------------------------------------------------------
# Scope statuses (security-critical vocabulary)
# ---------------------------------------------------------------------------

SCOPE_IN = "IN_SCOPE"
SCOPE_OUT = "OUT_OF_SCOPE"
SCOPE_UNKNOWN = "UNKNOWN"
SCOPE_PENDING = "PENDING_REVIEW"
SCOPE_CONFLICT = "CONFLICT"
SCOPE_STATUSES = (SCOPE_IN, SCOPE_OUT, SCOPE_UNKNOWN, SCOPE_PENDING, SCOPE_CONFLICT)

# ---------------------------------------------------------------------------
# Asset lifecycle statuses
# ---------------------------------------------------------------------------

STATUS_ACTIVE = "ACTIVE"
STATUS_INACTIVE = "INACTIVE"
STATUS_UNREACHABLE = "UNREACHABLE"
STATUS_UNKNOWN = "UNKNOWN"
ASSET_STATUSES = (STATUS_ACTIVE, STATUS_INACTIVE, STATUS_UNREACHABLE, STATUS_UNKNOWN)

# ---------------------------------------------------------------------------
# Relationship types
# ---------------------------------------------------------------------------

REL_HAS_SUBDOMAIN = "HAS_SUBDOMAIN"
REL_RESOLVES_TO = "RESOLVES_TO"
REL_HOSTED_ON = "HOSTED_ON"
REL_ANNOUNCED_BY_ASN = "ANNOUNCED_BY_ASN"
REL_USES_CERTIFICATE = "USES_CERTIFICATE"
REL_USES_TECHNOLOGY = "USES_TECHNOLOGY"
REL_DISCOVERED_BY = "DISCOVERED_BY"
REL_ASSOCIATED_WITH_PROGRAM = "ASSOCIATED_WITH_PROGRAM"
REL_REDIRECTS_TO = "REDIRECTS_TO"
RELATIONSHIP_TYPES = (
    REL_HAS_SUBDOMAIN,
    REL_RESOLVES_TO,
    REL_HOSTED_ON,
    REL_ANNOUNCED_BY_ASN,
    REL_USES_CERTIFICATE,
    REL_USES_TECHNOLOGY,
    REL_DISCOVERED_BY,
    REL_ASSOCIATED_WITH_PROGRAM,
    REL_REDIRECTS_TO,
)

# ---------------------------------------------------------------------------
# Event types
# ---------------------------------------------------------------------------

EVENT_ASSET_DISCOVERED = "ASSET_DISCOVERED"
EVENT_ASSET_REDISCOVERED = "ASSET_REDISCOVERED"
EVENT_ASSET_REMOVED = "ASSET_REMOVED_FROM_OBSERVATION"
EVENT_DNS_ADDED = "DNS_RECORD_ADDED"
EVENT_DNS_REMOVED = "DNS_RECORD_REMOVED"
EVENT_DNS_CHANGED = "DNS_RECORD_CHANGED"
EVENT_IP_CHANGED = "IP_CHANGED"
EVENT_CERT_DISCOVERED = "CERTIFICATE_DISCOVERED"
EVENT_CERT_EXPIRING = "CERTIFICATE_EXPIRING"
EVENT_CERT_REPLACED = "CERTIFICATE_REPLACED"
EVENT_TECH_CHANGED = "TECHNOLOGY_CHANGED"
EVENT_SCOPE_CHANGED = "SCOPE_CLASSIFICATION_CHANGED"
EVENT_ASSOCIATION_CHANGED = "ASSET_ASSOCIATION_CHANGED"
EVENT_TYPES = (
    EVENT_ASSET_DISCOVERED,
    EVENT_ASSET_REDISCOVERED,
    EVENT_ASSET_REMOVED,
    EVENT_DNS_ADDED,
    EVENT_DNS_REMOVED,
    EVENT_DNS_CHANGED,
    EVENT_IP_CHANGED,
    EVENT_CERT_DISCOVERED,
    EVENT_CERT_EXPIRING,
    EVENT_CERT_REPLACED,
    EVENT_TECH_CHANGED,
    EVENT_SCOPE_CHANGED,
    EVENT_ASSOCIATION_CHANGED,
)

# ---------------------------------------------------------------------------
# DNS record types
# ---------------------------------------------------------------------------

DNS_RECORD_TYPES = ("A", "AAAA", "CNAME", "MX", "NS", "TXT", "SOA", "CAA")

# ---------------------------------------------------------------------------
# Technology categories
# ---------------------------------------------------------------------------

TECH_CATEGORIES = (
    "Web Server",
    "Backend Framework",
    "Frontend Framework",
    "CMS",
    "JavaScript Library",
    "CDN",
    "WAF",
    "Cloud Provider",
    "API Technology",
    "Authentication Technology",
    "Other",
)

# ---------------------------------------------------------------------------
# Discovery job statuses
# ---------------------------------------------------------------------------

JOB_QUEUED = "QUEUED"
JOB_RUNNING = "RUNNING"
JOB_COMPLETED = "COMPLETED"
JOB_PARTIAL = "PARTIAL"
JOB_FAILED = "FAILED"
JOB_CANCELLED = "CANCELLED"
JOB_STATUSES = (JOB_QUEUED, JOB_RUNNING, JOB_COMPLETED, JOB_PARTIAL, JOB_FAILED, JOB_CANCELLED)


@dataclass
class Observation:
    """One normalized provider observation, ready for ingestion."""

    provider: str
    asset_type: str
    value: str
    metadata: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0
    observed_at: datetime | None = None
    program_id: Any = None  # ObjectId of the programs document, when known
    source: str | None = None  # bounty source (bugcrowd, hackerone, ...)
    slug: str | None = None  # program slug

    def __post_init__(self) -> None:
        if not (0.0 <= float(self.confidence) <= 1.0):
            raise ValueError("confidence must be between 0 and 1")
        if self.asset_type not in ASSET_TYPES:
            raise ValueError(f"unknown asset type: {self.asset_type!r}")
