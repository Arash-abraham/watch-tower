"""Centralized, conservative scope evaluation over structured rules.

Matching semantics (documented, tested):

* ``EXACT_DOMAIN``  matches that hostname only — never subdomains.
* ``WILDCARD_DOMAIN`` ``*.example.com`` matches strict subdomains
  only — never the apex, unless the platform documents otherwise.
* ``IP_ADDRESS``    exact canonical IP match.
* ``CIDR_RANGE``    membership of the canonical network.
* ``URL``           host match for hostname assets; host + path
  prefix for URL assets.
* Exclusions win by specificity (an exact exclusion overrides a
  broader wildcard inclusion). Equal specificity on both sides is a
  ``CONFLICT`` — never silently resolved toward inclusion.
* No match at all is ``UNKNOWN`` — never ``IN_SCOPE``.

Every evaluation returns the matching rule and a human-readable
reason so decisions are explainable and auditable.
"""

from __future__ import annotations

import ipaddress
from typing import Any

from core.asset_intelligence import normalizer as an
from core.diff import utcnow
from core.scope_intelligence.models import (
    INCLUSION_IN,
    INCLUSION_OUT,
    RULE_CIDR_RANGE,
    RULE_EXACT_DOMAIN,
    RULE_IP_ADDRESS,
    RULE_URL,
    RULE_URL_PATTERN,
    RULE_WILDCARD_DOMAIN,
    SCOPE_CONFLICT,
    SCOPE_IN,
    SCOPE_OUT,
    SCOPE_UNKNOWN,
)


def _normalize_asset(asset: str, asset_type: str) -> str | None:
    if asset_type in {"DOMAIN", "SUBDOMAIN", "HOSTNAME"}:
        return an.normalize_hostname(asset, allow_wildcard=True)
    if asset_type == "IP":
        return an.normalize_ip(asset)
    if asset_type == "URL":
        parsed = an.normalize_url(asset)
        if not parsed:
            return None
        return f"{parsed['scheme']}://{parsed['host']}:{parsed['port']}{parsed['path']}"
    return (asset or "").strip().lower() or None


def _rule_matches(rule: dict, asset_type: str, normalized: str) -> bool:
    if not rule.get("valid", True):
        return False
    rule_type = rule["rule_type"]
    value = rule.get("normalized_value") or ""

    if rule_type == RULE_EXACT_DOMAIN:
        return asset_type in {"DOMAIN", "SUBDOMAIN", "HOSTNAME"} and normalized == value

    if rule_type == RULE_WILDCARD_DOMAIN:
        if asset_type not in {"DOMAIN", "SUBDOMAIN", "HOSTNAME"}:
            return False
        base = value[2:] if value.startswith("*.") else value
        bare = normalized[2:] if normalized.startswith("*.") else normalized
        # Strict subdomains only; the apex never matches a wildcard.
        return bare != base and bare.endswith("." + base)

    if rule_type == RULE_IP_ADDRESS:
        return asset_type == "IP" and normalized == value

    if rule_type == RULE_CIDR_RANGE:
        if asset_type != "IP":
            return False
        try:
            return ipaddress.ip_address(normalized) in ipaddress.ip_network(value)
        except ValueError:
            return False

    if rule_type in {RULE_URL, RULE_URL_PATTERN}:
        parsed_rule = an.normalize_url(value) if "://" in value else None
        if parsed_rule is None:
            return False
        if asset_type in {"DOMAIN", "SUBDOMAIN", "HOSTNAME"}:
            return normalized == parsed_rule["host"]
        if asset_type == "URL":
            parsed_asset = an.normalize_url(normalized)
            return bool(parsed_asset) and parsed_asset["host"] == parsed_rule["host"] \
                and parsed_asset["path"].startswith(parsed_rule["path"])
        return False

    # Mobile/repo/other rules only match identical normalized strings.
    return normalized == value


def _specificity(rule: dict) -> tuple[int, int]:
    rule_type = rule["rule_type"]
    value = rule.get("normalized_value") or ""
    if rule_type in {RULE_EXACT_DOMAIN, RULE_IP_ADDRESS, RULE_URL}:
        return (3, len(value))
    if rule_type == RULE_CIDR_RANGE:
        try:
            return (2, ipaddress.ip_network(value).prefixlen)
        except ValueError:
            return (2, 0)
    if rule_type == RULE_WILDCARD_DOMAIN:
        base = value[2:] if value.startswith("*.") else value
        return (1, base.count(".") + 1)
    return (0, len(value))


class ScopeEvaluator:
    """Evaluate assets against one snapshot's rule set."""

    def __init__(self, rules: list[dict], *, version_number: int | None = None, program_id=None):
        self.rules = [r for r in (rules or []) if isinstance(r, dict)]
        self.version_number = version_number
        self.program_id = program_id
        self.in_rules = [r for r in self.rules if r.get("inclusion") == INCLUSION_IN]
        self.out_rules = [r for r in self.rules if r.get("inclusion") == INCLUSION_OUT]

    @classmethod
    def from_snapshot(cls, snapshot: dict) -> "ScopeEvaluator":
        return cls(snapshot.get("normalized_scope") or [],
                   version_number=snapshot.get("version_number"),
                   program_id=snapshot.get("program_id"))

    def evaluate(self, asset: str, asset_type: str = "SUBDOMAIN") -> dict:
        """Return a full, explainable evaluation result."""
        now = utcnow()
        result: dict[str, Any] = {
            "asset": asset,
            "asset_type": asset_type,
            "scope_status": SCOPE_UNKNOWN,
            "matching_rule": None,
            "excluding_rule": None,
            "rule_type": None,
            "reason": "no scope rule matches this asset",
            "evidence": {},
            "scope_version": self.version_number,
            "evaluated_at": now,
        }

        normalized = _normalize_asset(asset, asset_type)
        if normalized is None:
            result["reason"] = "asset value could not be normalized"
            return result
        result["evidence"]["normalized_asset"] = normalized

        in_hits = [r for r in self.in_rules if _rule_matches(r, asset_type, normalized)]
        out_hits = [r for r in self.out_rules if _rule_matches(r, asset_type, normalized)]
        in_hit = max(in_hits, key=_specificity, default=None)
        out_hit = max(out_hits, key=_specificity, default=None)

        if in_hit:
            result["matching_rule"] = {k: in_hit.get(k) for k in ("rule_id", "value", "rule_type", "inclusion")}
            result["rule_type"] = in_hit["rule_type"]
        if out_hit:
            result["excluding_rule"] = {k: out_hit.get(k) for k in ("rule_id", "value", "rule_type", "inclusion")}

        if in_hit and out_hit:
            in_spec, out_spec = _specificity(in_hit), _specificity(out_hit)
            if in_spec > out_spec:
                result["scope_status"] = SCOPE_IN
                result["reason"] = (f"inclusion rule {in_hit['value']} is more specific than "
                                    f"exclusion {out_hit['value']}")
            elif out_spec > in_spec:
                result["scope_status"] = SCOPE_OUT
                result["rule_type"] = out_hit["rule_type"]
                result["reason"] = (f"exclusion rule {out_hit['value']} is more specific than "
                                    f"inclusion {in_hit['value']}")
            else:
                result["scope_status"] = SCOPE_CONFLICT
                result["reason"] = (f"inclusion {in_hit['value']} and exclusion {out_hit['value']} "
                                    "match with equal specificity — manual review required")
        elif in_hit:
            result["scope_status"] = SCOPE_IN
            result["reason"] = f"matches inclusion rule {in_hit['value']} ({in_hit['rule_type']})"
        elif out_hit:
            result["scope_status"] = SCOPE_OUT
            result["rule_type"] = out_hit["rule_type"]
            result["reason"] = f"matches exclusion rule {out_hit['value']} ({out_hit['rule_type']})"

        return result

    def evaluate_batch(self, assets: list[tuple[str, str]]) -> list[dict]:
        return [self.evaluate(asset, asset_type) for asset, asset_type in assets]

    def find_conflicting_rules(self) -> list[dict]:
        """Identical normalized values present on both sides."""
        in_values = {(r.get("normalized_value") or r.get("value"), r["rule_type"]): r for r in self.in_rules}
        conflicts = []
        for rule in self.out_rules:
            key = (rule.get("normalized_value") or rule.get("value"), rule["rule_type"])
            if key in in_values:
                conflicts.append({"in_rule": in_values[key], "out_rule": rule, "value": key[0]})
        return conflicts
