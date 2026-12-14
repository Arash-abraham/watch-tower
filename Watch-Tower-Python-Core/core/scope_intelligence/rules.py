"""Structured scope rule parsing and normalization.

Turns a stored program document (``scopes``/``outScopes`` +
``scope_details`` from the existing collector) into normalized,
typed rules. Raw source metadata is preserved on each rule; invalid
entries become ``OTHER`` rules flagged ``valid=False`` rather than
silently dropped, so operators can see and fix bad source data.

Rule identity is deterministic:
``sha256(rule_type|inclusion|normalized_value)`` — the same rule from
any provider ordering hashes identically.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
from typing import Any

from core.asset_intelligence import normalizer as an
from core.scope_intelligence.models import (
    INCLUSION_IN,
    INCLUSION_OUT,
    RULE_ANDROID_PACKAGE,
    RULE_CIDR_RANGE,
    RULE_EXACT_DOMAIN,
    RULE_IOS_APPLICATION,
    RULE_IP_ADDRESS,
    RULE_MOBILE_APPLICATION,
    RULE_OTHER,
    RULE_SOURCE_CODE_REPOSITORY,
    RULE_URL,
    RULE_URL_PATTERN,
    RULE_WILDCARD_DOMAIN,
)

_ANDROID_RE = re.compile(r"\A[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*){2,}\Z")
_REPO_HOSTS = ("github.com", "gitlab.com", "bitbucket.org")
_IOS_MARKERS = ("itunes.apple.com", "apps.apple.com", "testflight.apple.com")
_PLAY_MARKERS = ("play.google.com",)

# Source asset-type hints (bugcrowd/hackerone/intigriti vocabulary).
_TYPE_HINTS = {
    RULE_ANDROID_PACKAGE: ("android", "google_play_app_id", "android_apk"),
    RULE_IOS_APPLICATION: ("ios", "apple_store_app_id", "ios_ipa"),
    RULE_MOBILE_APPLICATION: ("mobile", "application"),
    RULE_SOURCE_CODE_REPOSITORY: ("source_code", "code", "repository", "downloadable_executables"),
    RULE_CIDR_RANGE: ("cidr",),
    RULE_IP_ADDRESS: ("ip_address", "ip"),
    RULE_URL: ("url", "api", "website"),
}


def normalize_cidr(value: str) -> str | None:
    """Canonical CIDR (``192.0.2.10/24`` -> ``192.0.2.0/24``) or None."""
    if not isinstance(value, str) or "/" not in value:
        return None
    try:
        return str(ipaddress.ip_network(value.strip(), strict=False))
    except ValueError:
        return None


def _hint_type(asset_type: str | None) -> str | None:
    if not asset_type:
        return None
    hint = asset_type.strip().lower()
    for rule_type, markers in _TYPE_HINTS.items():
        if any(marker in hint for marker in markers):
            return rule_type
    return None


def classify_value(raw: str, asset_type: str | None = None) -> tuple[str, str | None]:
    """Classify one scope entry. Returns ``(rule_type, normalized)``.

    ``normalized`` is ``None`` when the value cannot be normalized for
    its detected type (the rule is kept but flagged invalid).
    """
    value = (raw or "").strip()
    if not value:
        return RULE_OTHER, None

    hinted = _hint_type(asset_type)

    # CIDR before IP (contains '/').
    cidr = normalize_cidr(value)
    if cidr:
        return RULE_CIDR_RANGE, cidr

    ip = an.normalize_ip(value)
    if ip:
        return RULE_IP_ADDRESS, ip

    lowered = value.lower()
    if lowered.startswith(("http://", "https://")):
        if any(marker in lowered for marker in _IOS_MARKERS):
            return RULE_IOS_APPLICATION, lowered
        if any(marker in lowered for marker in _PLAY_MARKERS):
            return RULE_ANDROID_PACKAGE, lowered
        parsed = an.normalize_url(value)
        if parsed is None:
            return RULE_URL, None
        host = parsed["host"]
        normalized = f"{parsed['scheme']}://{host}:{parsed['port']}{parsed['path']}"
        if any(host == repo or host.endswith("." + repo) for repo in _REPO_HOSTS):
            return RULE_SOURCE_CODE_REPOSITORY, normalized
        if "*" in parsed["path"] or "*" in value.split("://", 1)[-1].split("/", 1)[0]:
            return RULE_URL_PATTERN, normalized
        return RULE_URL, normalized

    if value.startswith("*."):
        host = an.normalize_hostname(value, allow_wildcard=True)
        return RULE_WILDCARD_DOMAIN, host

    # Wildcard elsewhere (e.g. ``example.*`` or ``api-*.example.com``)
    # is a URL/host pattern we keep but never evaluate permissively.
    if "*" in value:
        return RULE_URL_PATTERN, lowered

    if hinted == RULE_ANDROID_PACKAGE and _ANDROID_RE.match(value) and an.normalize_hostname(value) is None:
        return RULE_ANDROID_PACKAGE, lowered

    host = an.normalize_hostname(value, allow_url=False)
    if host:
        # Hinted mobile/repo types with a bare hostname value stay hinted.
        if hinted in {RULE_MOBILE_APPLICATION, RULE_IOS_APPLICATION, RULE_ANDROID_PACKAGE}:
            return hinted, lowered
        return RULE_EXACT_DOMAIN, host

    if hinted == RULE_ANDROID_PACKAGE and _ANDROID_RE.match(value):
        return RULE_ANDROID_PACKAGE, lowered
    if hinted:
        return hinted, lowered or None

    # Unclassifiable free text: keep the rule for auditing but never
    # give it a normalized value — it must not participate in matching.
    return RULE_OTHER, None


def rule_identity(rule_type: str, inclusion: str, normalized: str | None) -> str:
    raw = f"{rule_type}|{inclusion}|{normalized or ''}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _detail_for(details: list[dict], target: str) -> dict:
    for detail in details or []:
        if isinstance(detail, dict) and detail.get("target") == target:
            return detail
    return {}


_RESTRICTION_KEYS = ("instruction", "instructions", "restrictions", "description",
                     "eligible_for_bounty", "eligible_for_submission", "max_severity",
                     "availability_requirement", "confidentiality_requirement",
                     "integrity_requirement")


def _restrictions(detail: dict) -> dict:
    """Pick restriction/eligibility metadata out of raw source detail."""
    found = {}
    for key in _RESTRICTION_KEYS:
        if key in detail and detail[key] not in (None, "", []):
            found[key] = detail[key]
    return found


def parse_program_rules(program: dict) -> list[dict]:
    """Parse one stored program document into normalized rules.

    Returns a list of rule dicts (stable ordering by identity). Raw
    metadata is preserved under ``original``/``raw_detail``.
    """
    rules: dict[str, dict] = {}
    asset_types = program.get("asset_types") or {}
    scope_details = program.get("scope_details") or {}

    for inclusion, key, details in (
        (INCLUSION_IN, "scopes", scope_details.get("in") or []),
        (INCLUSION_OUT, "outScopes", scope_details.get("out") or []),
    ):
        for raw in program.get(key) or []:
            if not isinstance(raw, str) or not raw.strip():
                continue
            raw = raw.strip()
            detail = _detail_for(details, raw)
            source_type = asset_types.get(raw) or detail.get("type")
            rule_type, normalized = classify_value(raw, source_type)
            identity = rule_identity(rule_type, inclusion, normalized if normalized else raw.lower())
            existing = rules.get(identity)
            if existing is not None:
                # Duplicate rule: merge originals, keep first metadata.
                if raw not in existing["originals"]:
                    existing["originals"].append(raw)
                continue
            rules[identity] = {
                "rule_id": identity,
                "value": normalized if normalized is not None else raw,
                "normalized_value": normalized,
                "rule_type": rule_type,
                "inclusion": inclusion,
                "category": (source_type or "unknown"),
                "originals": [raw],
                "description": detail.get("description") or detail.get("instruction"),
                "restrictions": _restrictions(detail),
                "eligibility": {
                    "bounty": detail.get("eligible_for_bounty"),
                    "submission": detail.get("eligible_for_submission"),
                },
                "valid": normalized is not None,
                "source": program.get("source"),
            }

    return sorted(rules.values(), key=lambda rule: rule["rule_id"])


def scope_hash(rules: list[dict]) -> str:
    """Deterministic hash over the semantic content of a rule set.

    Independent of provider ordering and raw formatting: only
    ``rule_type|inclusion|normalized_value|restrictions`` contribute.
    """
    parts = []
    for rule in rules:
        restrictions = rule.get("restrictions") or {}
        restriction_blob = "&".join(f"{k}={restrictions[k]}" for k in sorted(restrictions))
        parts.append(f"{rule['rule_type']}|{rule['inclusion']}|{rule.get('normalized_value') or rule['value']}|{restriction_blob}")
    blob = "\n".join(sorted(parts))
    return hashlib.sha256(blob.encode()).hexdigest()


def raw_hash(program: dict) -> str:
    """Hash of the raw scope lists (order-independent) for auditing."""
    parts = sorted(f"in|{s}" for s in program.get("scopes") or []) + \
        sorted(f"out|{s}" for s in program.get("outScopes") or [])
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def is_valid_wildcard(rule: dict) -> bool:
    return rule.get("rule_type") == RULE_WILDCARD_DOMAIN and bool(rule.get("normalized_value"))


def cidr_size(normalized: str | None) -> int | None:
    """Number of addresses in a CIDR rule, for widen/narrow detection."""
    if not normalized:
        return None
    try:
        return ipaddress.ip_network(normalized).num_addresses
    except ValueError:
        return None
