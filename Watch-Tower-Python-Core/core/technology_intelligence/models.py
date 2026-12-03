"""Normalized detection objects and shared constants."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Signature match types (the signature database is data, not code)
# ---------------------------------------------------------------------------
MATCH_HEADER = "HEADER"                       # header name present
MATCH_HEADER_VALUE = "HEADER_VALUE"           # header value pattern
MATCH_HTML_META = "HTML_META"                 # <meta name=generator ...>
MATCH_HTML_CONTENT = "HTML_CONTENT"           # bounded HTML body pattern
MATCH_SCRIPT_PATH = "SCRIPT_PATH"             # <script src> path pattern
MATCH_CSS_PATH = "CSS_PATH"                   # stylesheet href pattern
MATCH_URL_PATTERN = "URL_PATTERN"             # request URL pattern
MATCH_TLS_ATTRIBUTE = "TLS_ATTRIBUTE"         # issuer/SAN attributes
MATCH_DNS_PATTERN = "DNS_PATTERN"             # CNAME/NS/TXT patterns
MATCH_RESPONSE_METADATA = "RESPONSE_METADATA" # status codes, cookies, timing

MATCH_TYPES = (
    MATCH_HEADER, MATCH_HEADER_VALUE, MATCH_HTML_META, MATCH_HTML_CONTENT,
    MATCH_SCRIPT_PATH, MATCH_CSS_PATH, MATCH_URL_PATTERN, MATCH_TLS_ATTRIBUTE,
    MATCH_DNS_PATTERN, MATCH_RESPONSE_METADATA,
)

# ---------------------------------------------------------------------------
# Detection methods
# ---------------------------------------------------------------------------
METHOD_PASSIVE = "PASSIVE"           # derived from stored/authorized data
METHOD_ACTIVE_HTTP = "ACTIVE_HTTP"   # scope-gated HTTP fingerprinting

# ---------------------------------------------------------------------------
# Version precision — conservative by design
# ---------------------------------------------------------------------------
VERSION_EXACT = "EXACT"      # e.g. 1.24.0
VERSION_FAMILY = "FAMILY"    # e.g. 1.24 or 1
VERSION_RANGE = "RANGE"      # e.g. >=5.0,<6.0 from an explicit statement
VERSION_UNKNOWN = "UNKNOWN"  # technology seen, version never guessed
VERSION_PRECISIONS = (VERSION_EXACT, VERSION_FAMILY, VERSION_RANGE, VERSION_UNKNOWN)

# ---------------------------------------------------------------------------
# History event types (exactly the eight required ones)
# ---------------------------------------------------------------------------
EVENT_FIRST_SEEN = "TECHNOLOGY_FIRST_SEEN"
EVENT_REDISCOVERED = "TECHNOLOGY_REDISCOVERED"
EVENT_REMOVED = "TECHNOLOGY_REMOVED_FROM_OBSERVATION"
EVENT_VERSION_CHANGED = "TECHNOLOGY_VERSION_CHANGED"
EVENT_CONFIDENCE_CHANGED = "TECHNOLOGY_CONFIDENCE_CHANGED"
EVENT_CATEGORY_CHANGED = "TECHNOLOGY_CATEGORY_CHANGED"
EVENT_CONFLICT_DETECTED = "TECHNOLOGY_CONFLICT_DETECTED"
EVENT_PROVIDER_FAILED = "TECHNOLOGY_PROVIDER_FAILED"

EVENT_TYPES = (
    EVENT_FIRST_SEEN, EVENT_REDISCOVERED, EVENT_REMOVED, EVENT_VERSION_CHANGED,
    EVENT_CONFIDENCE_CHANGED, EVENT_CATEGORY_CHANGED, EVENT_CONFLICT_DETECTED,
    EVENT_PROVIDER_FAILED,
)

# Priorities reuse the Module 02 ladder so notification plumbing is shared.
PRIORITY_CRITICAL = "CRITICAL"
PRIORITY_HIGH = "HIGH"
PRIORITY_MEDIUM = "MEDIUM"
PRIORITY_LOW = "LOW"
PRIORITY_INFO = "INFO"
PRIORITIES = (PRIORITY_CRITICAL, PRIORITY_HIGH, PRIORITY_MEDIUM, PRIORITY_LOW, PRIORITY_INFO)

EVENT_PRIORITIES = {
    EVENT_FIRST_SEEN: PRIORITY_MEDIUM,
    EVENT_REDISCOVERED: PRIORITY_INFO,
    EVENT_REMOVED: PRIORITY_LOW,
    EVENT_VERSION_CHANGED: PRIORITY_HIGH,
    EVENT_CONFIDENCE_CHANGED: PRIORITY_INFO,
    EVENT_CATEGORY_CHANGED: PRIORITY_MEDIUM,
    EVENT_CONFLICT_DETECTED: PRIORITY_MEDIUM,
    EVENT_PROVIDER_FAILED: PRIORITY_LOW,
}

# Observation lifecycle (history is never deleted).
OBS_ACTIVE = "ACTIVE"
OBS_STALE = "STALE"
OBS_REMOVED = "REMOVED"

# Exposure labels — never "VULNERABLE": an advisory match is a signal
# for manual review, not a confirmed vulnerability.
LABEL_POSSIBLE_EXPOSURE = "POSSIBLE_EXPOSURE"
LABEL_OUTDATED = "OUTDATED_TECHNOLOGY"
LABEL_END_OF_LIFE = "END_OF_LIFE"
LABEL_ADVISORY_MATCH = "ADVISORY_MATCH"
LABEL_NEEDS_REVIEW = "NEEDS_MANUAL_REVIEW"
EXPOSURE_LABELS = (LABEL_POSSIBLE_EXPOSURE, LABEL_OUTDATED, LABEL_END_OF_LIFE,
                   LABEL_ADVISORY_MATCH, LABEL_NEEDS_REVIEW)

# Fingerprint job lifecycle.
JOB_QUEUED = "QUEUED"
JOB_RUNNING = "RUNNING"
JOB_SUCCESS = "SUCCESS"
JOB_FAILED = "FAILED"
JOB_CANCELLED = "CANCELLED"
JOB_STATUSES = (JOB_QUEUED, JOB_RUNNING, JOB_SUCCESS, JOB_FAILED, JOB_CANCELLED)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Detection:
    """One normalized technology detection.

    ``confidence`` is between 0 and 1 and expresses detection
    confidence only — it is neither certainty nor risk.
    """

    technology: str
    category: str
    version: str | None = None
    version_precision: str = VERSION_UNKNOWN
    confidence: float = 0.5
    evidence: list[dict] = field(default_factory=list)
    detection_method: str = METHOD_PASSIVE
    provider: str = ""
    observed_at: datetime | None = None
    signature_ids: list[str] = field(default_factory=list)
    auth_kind: str | None = None

    def __post_init__(self) -> None:
        self.technology = (self.technology or "").strip()
        self.confidence = max(0.0, min(1.0, float(self.confidence)))
        if self.observed_at is None:
            self.observed_at = utcnow()

    def key(self) -> str:
        return self.technology.lower()

    def to_dict(self) -> dict:
        return {
            "technology": self.technology,
            "category": self.category,
            "version": self.version,
            "version_precision": self.version_precision,
            "confidence": self.confidence,
            "evidence": list(self.evidence),
            "detection_method": self.detection_method,
            "provider": self.provider,
            "observed_at": self.observed_at,
            "signature_ids": list(self.signature_ids),
            "auth_kind": self.auth_kind,
        }


def make_evidence(kind: str, value: str, *, source: str = "", max_length: int = 300) -> dict:
    """Build one evidence record. Evidence is always preserved."""
    return {
        "kind": kind,
        "value": (value or "")[:max_length],
        "source": source,
        "captured_at": utcnow(),
    }
