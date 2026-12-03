"""Rule-level and semantic scope diffing.

Compares two snapshots' normalized rule sets and classifies every
difference by its authorization impact:

* ``EXPANSION``  — new inclusion, broadened wildcard, wider CIDR,
  removed exclusion;
* ``RESTRICTION`` — removed inclusion, narrowed wildcard, smaller
  CIDR, new exclusion, restriction added to an existing rule;
* ``NEUTRAL``    — description/metadata-only change, formatting change.

Semantic awareness: ``api.example.com`` -> ``*.api.example.com`` is a
*different* rule (wildcard vs exact) and is reported as a semantic
change (removal + addition linked as MODIFIED/semantic), never as a
formatting difference.
"""

from __future__ import annotations

from core.scope_intelligence.models import (
    IMPACT_EXPANSION,
    IMPACT_NEUTRAL,
    IMPACT_RESTRICTION,
    INCLUSION_IN,
    INCLUSION_OUT,
    RULE_CIDR_RANGE,
    RULE_EXACT_DOMAIN,
    RULE_WILDCARD_DOMAIN,
)
from core.scope_intelligence.rules import cidr_size


def _index(rules: list[dict]) -> dict[str, dict]:
    return {rule["rule_id"]: rule for rule in rules or []}


def _value_key(rule: dict) -> tuple[str, str]:
    """Same value + inclusion, possibly different type/metadata."""
    return (rule.get("normalized_value") or rule.get("value") or "", rule["inclusion"])


def _base_host(rule: dict) -> str | None:
    value = rule.get("normalized_value") or ""
    if rule["rule_type"] == RULE_WILDCARD_DOMAIN and value.startswith("*."):
        return value[2:]
    if rule["rule_type"] == RULE_EXACT_DOMAIN:
        return value
    return None


def _impact_of_added(rule: dict) -> str:
    return IMPACT_EXPANSION if rule["inclusion"] == INCLUSION_IN else IMPACT_RESTRICTION


def _impact_of_removed(rule: dict) -> str:
    return IMPACT_RESTRICTION if rule["inclusion"] == INCLUSION_IN else IMPACT_EXPANSION


def _detect_semantic_pairs(added: list[dict], removed: list[dict]) -> list[dict]:
    """Pair added/removed rules that share a hostname base but differ
    semantically (exact <-> wildcard, wildcard broadened/narrowed,
    CIDR widened/narrowed). Returns semantic change records."""
    semantic: list[dict] = []
    used_added: set[str] = set()
    used_removed: set[str] = set()

    for old in removed:
        for new in added:
            if new["rule_id"] in used_added or old["rule_id"] in used_removed:
                continue
            if new["inclusion"] != old["inclusion"]:
                continue

            # exact <-> wildcard over the same base host
            old_base, new_base = _base_host(old), _base_host(new)
            if old_base and new_base:
                if old["rule_type"] == RULE_EXACT_DOMAIN and new["rule_type"] == RULE_WILDCARD_DOMAIN \
                        and (new_base == old_base or old_base.endswith("." + new_base)):
                    impact = IMPACT_EXPANSION if new["inclusion"] == INCLUSION_IN else IMPACT_RESTRICTION
                    semantic.append({"kind": "wildcard_broadened", "old": old, "new": new, "impact": impact,
                                     "note": f"exact rule {old['value']} replaced by wildcard {new['value']}"})
                    used_added.add(new["rule_id"])
                    used_removed.add(old["rule_id"])
                    continue
                if old["rule_type"] == RULE_WILDCARD_DOMAIN and new["rule_type"] == RULE_EXACT_DOMAIN \
                        and (old_base == new_base or new_base.endswith("." + old_base)):
                    impact = IMPACT_RESTRICTION if new["inclusion"] == INCLUSION_IN else IMPACT_EXPANSION
                    semantic.append({"kind": "wildcard_narrowed", "old": old, "new": new, "impact": impact,
                                     "note": f"wildcard {old['value']} replaced by exact rule {new['value']}"})
                    used_added.add(new["rule_id"])
                    used_removed.add(old["rule_id"])
                    continue
                # wildcard depth change: *.example.com -> *.api.example.com
                if old["rule_type"] == RULE_WILDCARD_DOMAIN and new["rule_type"] == RULE_WILDCARD_DOMAIN \
                        and (new_base.endswith("." + old_base) or old_base.endswith("." + new_base)):
                    broadened = old_base.endswith("." + new_base)
                    if new["inclusion"] == INCLUSION_OUT:
                        broadened = not broadened
                    semantic.append({
                        "kind": "wildcard_broadened" if broadened else "wildcard_narrowed",
                        "old": old, "new": new,
                        "impact": IMPACT_EXPANSION if broadened else IMPACT_RESTRICTION,
                        "note": f"wildcard base changed {old['value']} -> {new['value']}"})
                    used_added.add(new["rule_id"])
                    used_removed.add(old["rule_id"])
                    continue

            # CIDR widened/narrowed over overlapping networks
            if old["rule_type"] == RULE_CIDR_RANGE and new["rule_type"] == RULE_CIDR_RANGE:
                old_size, new_size = cidr_size(old.get("normalized_value")), cidr_size(new.get("normalized_value"))
                if old_size and new_size and _cidr_overlap(old.get("normalized_value"), new.get("normalized_value")):
                    widened = new_size > old_size
                    if new["inclusion"] == INCLUSION_OUT:
                        widened = not widened
                    semantic.append({
                        "kind": "cidr_widened" if widened else "cidr_narrowed",
                        "old": old, "new": new,
                        "impact": IMPACT_EXPANSION if widened else IMPACT_RESTRICTION,
                        "note": f"CIDR changed {old['value']} -> {new['value']}"})
                    used_added.add(new["rule_id"])
                    used_removed.add(old["rule_id"])

    return semantic


def _cidr_overlap(a: str | None, b: str | None) -> bool:
    import ipaddress

    try:
        net_a, net_b = ipaddress.ip_network(a), ipaddress.ip_network(b)
    except (ValueError, TypeError):
        return False
    if net_a.version != net_b.version:
        return False
    return net_a.overlaps(net_b)


def diff_snapshots(old_snapshot: dict | None, new_snapshot: dict) -> dict:
    """Diff two snapshots. ``old_snapshot`` may be None (first version).

    Returns ``{added, removed, modified, unchanged, semantic_changes,
    expansion_count, restriction_count, neutral_count}``.
    """
    old_rules = _index((old_snapshot or {}).get("normalized_scope") or [])
    new_rules = _index(new_snapshot.get("normalized_scope") or [])

    added_ids = new_rules.keys() - old_rules.keys()
    removed_ids = old_rules.keys() - new_rules.keys()
    common_ids = old_rules.keys() & new_rules.keys()

    added = [new_rules[i] for i in sorted(added_ids)]
    removed = [old_rules[i] for i in sorted(removed_ids)]

    # Same identity, different metadata => modified (NEUTRAL unless
    # restrictions/eligibility changed).
    modified: list[dict] = []
    unchanged: list[dict] = []
    for rule_id in sorted(common_ids):
        old, new = old_rules[rule_id], new_rules[rule_id]
        changes = {}
        if (old.get("restrictions") or {}) != (new.get("restrictions") or {}):
            changes["restrictions"] = {"old": old.get("restrictions"), "new": new.get("restrictions")}
        if (old.get("eligibility") or {}) != (new.get("eligibility") or {}):
            changes["eligibility"] = {"old": old.get("eligibility"), "new": new.get("eligibility")}
        if (old.get("category") or "unknown") != (new.get("category") or "unknown"):
            changes["category"] = {"old": old.get("category"), "new": new.get("category")}
        if (old.get("description") or None) != (new.get("description") or None):
            changes["description"] = {"old": old.get("description"), "new": new.get("description")}
        if changes:
            # Restriction/eligibility changes have authorization impact;
            # description/category changes are neutral.
            has_authz = "restrictions" in changes or "eligibility" in changes
            modified.append({
                "rule": new,
                "changes": changes,
                "impact": IMPACT_RESTRICTION if has_authz else IMPACT_NEUTRAL,
            })
        else:
            unchanged.append(new)

    # Same value key but a different identity (type flipped or
    # inclusion stayed): handled by the semantic pairing below.
    semantic = _detect_semantic_pairs(added, removed)
    paired_added = {s["new"]["rule_id"] for s in semantic}
    paired_removed = {s["old"]["rule_id"] for s in semantic}

    plain_added = [r for r in added if r["rule_id"] not in paired_added]
    plain_removed = [r for r in removed if r["rule_id"] not in paired_removed]

    expansion = sum(1 for r in plain_added if _impact_of_added(r) == IMPACT_EXPANSION) \
        + sum(1 for r in plain_removed if _impact_of_removed(r) == IMPACT_EXPANSION) \
        + sum(1 for s in semantic if s["impact"] == IMPACT_EXPANSION)
    restriction = sum(1 for r in plain_added if _impact_of_added(r) == IMPACT_RESTRICTION) \
        + sum(1 for r in plain_removed if _impact_of_removed(r) == IMPACT_RESTRICTION) \
        + sum(1 for s in semantic if s["impact"] == IMPACT_RESTRICTION) \
        + sum(1 for m in modified if m["impact"] == IMPACT_RESTRICTION)
    neutral = sum(1 for m in modified if m["impact"] == IMPACT_NEUTRAL)

    return {
        "added": plain_added,
        "removed": plain_removed,
        "modified": modified,
        "unchanged": unchanged,
        "semantic_changes": semantic,
        "expansion_count": expansion,
        "restriction_count": restriction,
        "neutral_count": neutral,
        "old_version": (old_snapshot or {}).get("version_number"),
        "new_version": new_snapshot.get("version_number"),
    }
