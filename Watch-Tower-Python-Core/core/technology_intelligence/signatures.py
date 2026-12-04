"""Signature database and matching engine.

Signatures are **data, not code**: they live in
``data/technology_signatures.json`` (plus an optional custom file via
``TECH_SIGNATURE_PATH``) and are validated before use. Each signature
carries a confidence weight, an optional version-extraction rule, an
evidence description and false-positive notes, and can be disabled
without redeploying code.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from core.technology_intelligence import taxonomy, versions
from core.technology_intelligence.models import (
    MATCH_CSS_PATH, MATCH_DNS_PATTERN, MATCH_HEADER, MATCH_HEADER_VALUE,
    MATCH_HTML_CONTENT, MATCH_HTML_META, MATCH_RESPONSE_METADATA,
    MATCH_SCRIPT_PATH, MATCH_TLS_ATTRIBUTE, MATCH_TYPES, MATCH_URL_PATTERN,
    VERSION_UNKNOWN, make_evidence,
)

log = logging.getLogger(__name__)

BUILTIN_PATH = Path(__file__).resolve().parent / "data" / "technology_signatures.json"

MAX_PATTERN_LENGTH = 400
# Bounded inputs are the primary ReDoS defence; this heuristic also
# rejects classic catastrophic constructs like (a+)+ up front.
# Bounded repetition such as (…){1,3} stays allowed — only an
# UNBOUNDED quantifier applied to a group that itself contains an
# unbounded quantifier is refused.
_NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)\s*[+*]")

REQUIRED_FIELDS = ("id", "technology", "category", "match_type", "pattern",
                   "confidence_weight", "evidence_description", "enabled", "version")

# Input caps (defence in depth, keeps regex evaluation bounded).
MAX_HTML = 200_000
MAX_HEADER_BLOB = 16_000
MAX_LIST_ITEMS = 200
MAX_ITEM_LENGTH = 1_000


class SignatureError(ValueError):
    """Raised when a signature fails validation."""


def validate_signature(raw: dict) -> dict:
    """Validate one raw signature dict; returns the cleaned signature."""
    for field in REQUIRED_FIELDS:
        if field not in raw:
            raise SignatureError(f"signature missing field {field!r}: {raw.get('id', '?')}")
    sig_id = str(raw["id"]).strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,80}", sig_id):
        raise SignatureError(f"invalid signature id {sig_id!r}")
    category = taxonomy.normalize_category(raw["category"])
    if category is None:
        raise SignatureError(f"{sig_id}: unknown category {raw['category']!r}")
    match_type = raw["match_type"]
    if match_type not in MATCH_TYPES:
        raise SignatureError(f"{sig_id}: unknown match type {match_type!r}")
    pattern = raw["pattern"]
    if not isinstance(pattern, str) or not pattern or len(pattern) > MAX_PATTERN_LENGTH:
        raise SignatureError(f"{sig_id}: pattern missing or longer than {MAX_PATTERN_LENGTH} chars")
    if _NESTED_QUANTIFIER.search(pattern):
        raise SignatureError(f"{sig_id}: pattern rejected (nested quantifiers are unsafe)")
    try:
        compiled = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise SignatureError(f"{sig_id}: pattern does not compile: {exc}") from exc
    version_rule = raw.get("version_extraction") or None
    compiled_version = None
    if version_rule:
        if len(version_rule) > MAX_PATTERN_LENGTH or _NESTED_QUANTIFIER.search(version_rule):
            raise SignatureError(f"{sig_id}: version_extraction rejected as unsafe")
        try:
            compiled_version = re.compile(version_rule, re.IGNORECASE)
        except re.error as exc:
            raise SignatureError(f"{sig_id}: version_extraction does not compile: {exc}") from exc
        if compiled_version.groups < 1:
            raise SignatureError(f"{sig_id}: version_extraction needs one capture group")
    weight = float(raw["confidence_weight"])
    if not 0.0 < weight <= 1.0:
        raise SignatureError(f"{sig_id}: confidence_weight must be in (0, 1]")
    return {
        "id": sig_id,
        "technology": str(raw["technology"]).strip(),
        "category": category,
        "match_type": match_type,
        "pattern": pattern,
        "confidence_weight": weight,
        "version_extraction": version_rule,
        "evidence_description": str(raw.get("evidence_description") or ""),
        "false_positive_notes": str(raw.get("false_positive_notes") or ""),
        "enabled": bool(raw["enabled"]),
        "version": int(raw["version"]),
        # Optional selectors depending on match type.
        "header": (raw.get("header") or "").lower() or None,
        "meta_name": (raw.get("meta_name") or "").lower() or None,
        "attribute": (raw.get("attribute") or "").lower() or None,
        "record_type": (raw.get("record_type") or "").lower() or None,
        "auth_kind": raw.get("auth_kind") or None,
        "_compiled": compiled,
        "_compiled_version": compiled_version,
    }


def load_signatures(custom_path: str | None = None) -> tuple[list[dict], list[str]]:
    """Load builtin + optional custom signatures.

    Returns ``(signatures, problems)``. Invalid or duplicate
    signatures are skipped and reported, never silently dropped.
    """
    problems: list[str] = []
    raw_items: list[dict] = []
    for path in filter(None, [BUILTIN_PATH, Path(custom_path) if custom_path else None]):
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"cannot load signature file {path}: {exc}")
            continue
        if not isinstance(payload, list):
            problems.append(f"signature file {path} must contain a JSON list")
            continue
        raw_items.extend(payload)

    signatures: list[dict] = []
    seen_ids: set[str] = set()
    seen_rules: set[tuple] = set()
    for raw in raw_items:
        try:
            sig = validate_signature(raw)
        except (SignatureError, TypeError, ValueError) as exc:
            problems.append(str(exc))
            continue
        if sig["id"] in seen_ids:
            problems.append(f"duplicate signature id {sig['id']!r} — later copy skipped")
            continue
        rule_key = (sig["technology"].lower(), sig["match_type"], sig["pattern"].lower(),
                    sig["header"], sig["meta_name"], sig["attribute"], sig["record_type"])
        if rule_key in seen_rules:
            problems.append(f"duplicate rule in {sig['id']!r} — identical pattern already registered")
            continue
        seen_ids.add(sig["id"])
        seen_rules.add(rule_key)
        signatures.append(sig)
    return signatures, problems


def _cap(value, limit=MAX_ITEM_LENGTH) -> str:
    return str(value or "")[:limit]


class SignatureEngine:
    """Match validated signatures against collected signals.

    ``signals`` is a plain dict assembled by the fingerprint
    providers::

        {"url": str, "status": int, "headers": {name: value},
         "html": str, "meta": {name: content}, "scripts": [...],
         "stylesheets": [...], "cookies": [...],
         "tls": {"issuer": str, "subject": str, "sans": [...]},
         "dns": {"cname": [...], "ns": [...], "txt": [...]}}
    """

    def __init__(self, signatures: list[dict] | None = None, *, custom_path: str | None = None):
        if signatures is None:
            signatures, problems = load_signatures(custom_path)
            for problem in problems:
                log.warning("signature problem: %s", problem)
            self.problems = problems
        else:
            self.problems = []
        self.signatures = [s for s in signatures if s.get("enabled")]
        self.disabled = [s for s in signatures if not s.get("enabled")]

    # -- single-signature evaluation ------------------------------------
    def _candidates(self, sig: dict, signals: dict):
        """Yield ``(text, source_label)`` pairs this signature inspects."""
        mt = sig["match_type"]
        headers = {str(k).lower(): _cap(v) for k, v in (signals.get("headers") or {}).items()}
        if mt == MATCH_HEADER:
            for name in list(headers)[:MAX_LIST_ITEMS]:
                yield name, f"header name {name}"
        elif mt == MATCH_HEADER_VALUE:
            if sig["header"]:
                value = headers.get(sig["header"])
                if value is not None:
                    yield value, f"header {sig['header']}"
            else:
                blob = " ".join(f"{k}: {v}" for k, v in headers.items())[:MAX_HEADER_BLOB]
                yield blob, "headers"
        elif mt == MATCH_HTML_META:
            meta = {str(k).lower(): _cap(v) for k, v in (signals.get("meta") or {}).items()}
            if sig["meta_name"]:
                value = meta.get(sig["meta_name"])
                if value is not None:
                    yield value, f"meta {sig['meta_name']}"
            else:
                for name, value in list(meta.items())[:MAX_LIST_ITEMS]:
                    yield value, f"meta {name}"
        elif mt == MATCH_HTML_CONTENT:
            yield _cap(signals.get("html"), MAX_HTML), "html body"
        elif mt == MATCH_SCRIPT_PATH:
            for src in (signals.get("scripts") or [])[:MAX_LIST_ITEMS]:
                yield _cap(src), "script src"
        elif mt == MATCH_CSS_PATH:
            for href in (signals.get("stylesheets") or [])[:MAX_LIST_ITEMS]:
                yield _cap(href), "stylesheet href"
        elif mt == MATCH_URL_PATTERN:
            yield _cap(signals.get("url")), "url"
        elif mt == MATCH_TLS_ATTRIBUTE:
            tls = signals.get("tls") or {}
            if sig["attribute"]:
                values = tls.get(sig["attribute"])
                values = values if isinstance(values, list) else [values]
                for value in values[:MAX_LIST_ITEMS]:
                    if value:
                        yield _cap(value), f"tls {sig['attribute']}"
            else:
                for attr in ("issuer", "subject"):
                    if tls.get(attr):
                        yield _cap(tls[attr]), f"tls {attr}"
        elif mt == MATCH_DNS_PATTERN:
            dns = signals.get("dns") or {}
            record_types = [sig["record_type"]] if sig["record_type"] else ["cname", "ns", "txt"]
            for rtype in record_types:
                for value in (dns.get(rtype) or [])[:MAX_LIST_ITEMS]:
                    yield _cap(value), f"dns {rtype}"
        elif mt == MATCH_RESPONSE_METADATA:
            parts = [f"status:{signals.get('status')}"] if signals.get("status") else []
            parts += [f"cookie:{str(c).lower()}" for c in (signals.get("cookies") or [])[:MAX_LIST_ITEMS]]
            yield " ".join(parts), "response metadata"

    def match(self, signals: dict, *, match_types: tuple | list | None = None) -> list[dict]:
        """Return raw signature matches with preserved evidence.

        A version is only reported when the signature carries an
        explicit ``version_extraction`` rule that matches — versions
        are never inferred from ambiguous signatures.
        """
        results: list[dict] = []
        for sig in self.signatures:
            if match_types is not None and sig["match_type"] not in match_types:
                continue
            for text, source in self._candidates(sig, signals):
                found = sig["_compiled"].search(text)
                if not found:
                    continue
                version = None
                precision = VERSION_UNKNOWN
                if sig["_compiled_version"] is not None:
                    vm = sig["_compiled_version"].search(text)
                    if vm and vm.group(1):
                        version, precision = versions.normalize_version(vm.group(1))
                results.append({
                    "signature": sig,
                    "signature_id": sig["id"],
                    "technology": sig["technology"],
                    "category": sig["category"],
                    "auth_kind": sig["auth_kind"],
                    "match_type": sig["match_type"],
                    "confidence_weight": sig["confidence_weight"],
                    "version": version,
                    "version_precision": precision,
                    "evidence": make_evidence(
                        sig["match_type"],
                        found.group(0),
                        source=f"{source} — {sig['evidence_description']}",
                    ),
                })
                break  # one hit per signature is enough; evidence kept
        return results
