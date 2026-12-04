"""Scope classification against existing program rules.

Every asset gets an explicit classification:

* ``IN_SCOPE`` — a program in-scope rule matches the asset directly;
* ``OUT_OF_SCOPE`` — a program out-of-scope rule matches (and no
  in-scope rule also matches);
* ``CONFLICT`` — in-scope and out-of-scope rules of equal specificity
  both match (a more specific rule otherwise wins the tie);
* ``UNKNOWN`` — no rule matches. This is the default for assets only
  *related* to in-scope assets (shared IP, ASN, certificate, DNS).
  Relationships are intelligence, not authorization.

Supported rule shapes (as stored in ``programs.scopes`` /
``programs.outScopes`` by the collector normalizer):

* exact hostname: ``api.example.com``
* wildcard: ``*.example.com`` (matches strict subdomains, not apex)
* IP exact: ``203.0.113.10`` and CIDR: ``203.0.113.0/24`` (CIDR only
  when the program literally lists a CIDR)
* URL: ``https://app.example.com/`` (host + path prefix match)
* unparseable entries are ignored for matching but reported in
  ``evidence["unparseable_rules"]`` so operators can fix the data.
"""

from __future__ import annotations

import ipaddress
import logging

from core.asset_intelligence import normalizer
from core.asset_intelligence.models import (
    SCOPE_CONFLICT,
    SCOPE_IN,
    SCOPE_OUT,
    SCOPE_UNKNOWN,
)

log = logging.getLogger(__name__)


def _parse_rule(entry):
    """Parse one scope entry into a matchable rule dict or ``None``."""
    if not isinstance(entry, str):
        return None
    raw = entry.strip()
    if not raw:
        return None

    # CIDR
    if "/" in raw and "://" not in raw:
        try:
            network = ipaddress.ip_network(raw, strict=False)
            return {"kind": "cidr", "network": network, "raw": raw}
        except ValueError:
            return None

    # URL
    if raw.lower().startswith(("http://", "https://")):
        parsed = normalizer.normalize_url(raw)
        if not parsed:
            return None
        return {"kind": "url", "host": parsed["host"], "path": parsed["path"], "raw": raw}

    # Wildcard hostname
    if raw.startswith("*."):
        host = normalizer.normalize_hostname(raw, allow_wildcard=True)
        if not host:
            return None
        return {"kind": "wildcard", "host": host[2:], "raw": raw}

    # IP exact
    ip = normalizer.normalize_ip(raw)
    if ip:
        return {"kind": "ip", "ip": ip, "raw": raw}

    # Hostname exact (may carry a port, which is ignored for scope)
    host = normalizer.normalize_hostname(raw)
    if host:
        return {"kind": "host", "host": host, "raw": raw}

    return None


def _rule_matches(rule: dict, asset_type: str, canonical: str) -> bool:
    kind = rule["kind"]
    if kind == "cidr":
        if asset_type != "IP":
            return False
        try:
            return ipaddress.ip_address(canonical) in rule["network"]
        except ValueError:
            return False
    if kind == "ip":
        return asset_type == "IP" and canonical == rule["ip"]
    if kind == "host":
        return asset_type in {"DOMAIN", "SUBDOMAIN"} and canonical == rule["host"]
    if kind == "wildcard":
        if asset_type not in {"DOMAIN", "SUBDOMAIN"}:
            return False
        bare = canonical[2:] if canonical.startswith("*.") else canonical
        return bare != rule["host"] and bare.endswith("." + rule["host"])
    if kind == "url":
        if asset_type in {"DOMAIN", "SUBDOMAIN"}:
            return canonical == rule["host"]
        if asset_type == "URL":
            parsed = normalizer.normalize_url(canonical)
            return bool(parsed) and parsed["host"] == rule["host"] and parsed["path"].startswith(rule["path"])
        return False
    return False


def _specificity(rule: dict) -> tuple[int, int]:
    """Rank how specific a rule is (exact > CIDR > wildcard).

    The second component breaks ties inside a kind: deeper wildcard
    bases and tighter CIDR prefixes are more specific.
    """
    kind = rule["kind"]
    if kind in {"host", "ip", "url"}:
        return (3, len(rule.get("host") or rule.get("ip") or ""))
    if kind == "cidr":
        return (2, rule["network"].prefixlen)
    if kind == "wildcard":
        return (1, rule["host"].count(".") + 1)
    return (0, 0)


class ScopeResolver:
    """Classify assets against one program's scope rules."""

    def __init__(self, program: dict):
        self.program = program or {}
        self.in_rules = [r for r in (_parse_rule(e) for e in self.program.get("scopes") or []) if r]
        self.out_rules = [r for r in (_parse_rule(e) for e in self.program.get("outScopes") or []) if r]
        self.unparseable = [
            e
            for e in list(self.program.get("scopes") or []) + list(self.program.get("outScopes") or [])
            if isinstance(e, str) and e.strip() and _parse_rule(e) is None
        ]

    def classify(self, asset_type: str, canonical: str) -> tuple[str, dict]:
        """Return ``(scope_status, evidence)`` for one asset.

        When both an in-scope and an out-of-scope rule match, the more
        *specific* rule wins (an explicit ``blocked.example.com``
        exclusion overrides a broad ``*.example.com`` grant). Equal
        specificity — e.g. the same rule listed on both sides — is a
        genuine ``CONFLICT`` and must never enter active workflows.
        """
        in_hits = [r for r in self.in_rules if _rule_matches(r, asset_type, canonical)]
        out_hits = [r for r in self.out_rules if _rule_matches(r, asset_type, canonical)]
        in_hit = max(in_hits, key=_specificity, default=None)
        out_hit = max(out_hits, key=_specificity, default=None)
        evidence: dict = {
            "in_rule": in_hit["raw"] if in_hit else None,
            "out_rule": out_hit["raw"] if out_hit else None,
            "unparseable_rules": self.unparseable[:20],
        }
        if in_hit and out_hit:
            in_spec, out_spec = _specificity(in_hit), _specificity(out_hit)
            if in_spec > out_spec:
                return SCOPE_IN, evidence
            if out_spec > in_spec:
                return SCOPE_OUT, evidence
            return SCOPE_CONFLICT, evidence
        if in_hit:
            return SCOPE_IN, evidence
        if out_hit:
            return SCOPE_OUT, evidence
        return SCOPE_UNKNOWN, evidence

    def is_authorized_for_active(self, asset_type: str, canonical: str) -> bool:
        """Only ``IN_SCOPE`` assets may enter active scanning workflows."""
        status, _ = self.classify(asset_type, canonical)
        return status == SCOPE_IN
