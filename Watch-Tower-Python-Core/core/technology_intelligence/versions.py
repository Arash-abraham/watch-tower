"""Conservative version detection and comparison.

Rules the whole engine follows:

* a version is recorded only with explicit evidence (an extraction
  rule that matched) — the engine never fabricates precision;
* precision is explicit: ``EXACT`` (1.24.0), ``FAMILY`` (1.24 or 1),
  ``RANGE`` (an explicitly stated range) or ``UNKNOWN``;
* comparisons only happen between parseable numeric versions and
  return ``None`` when uncertain instead of guessing.
"""

from __future__ import annotations

import re

from core.technology_intelligence.models import (
    VERSION_EXACT, VERSION_FAMILY, VERSION_RANGE, VERSION_UNKNOWN,
)

_VERSION_RE = re.compile(r"^v?(\d+(?:\.\d+){0,3})(?:[-+][0-9A-Za-z.-]{0,32})?$")
_RANGE_RE = re.compile(r"^[<>=!~^]{1,2}\s*v?\d")


def normalize_version(raw: str | None) -> tuple[str | None, str]:
    """Return ``(normalized_version, precision)``.

    Anything that does not look like a version yields
    ``(None, UNKNOWN)`` — never a guess.
    """
    if raw is None:
        return None, VERSION_UNKNOWN
    candidate = str(raw).strip()
    if not candidate or len(candidate) > 64:
        return None, VERSION_UNKNOWN
    if _RANGE_RE.match(candidate):
        return candidate, VERSION_RANGE
    match = _VERSION_RE.match(candidate)
    if not match:
        return None, VERSION_UNKNOWN
    numeric = match.group(1)
    dots = numeric.count(".")
    if dots >= 2:
        return numeric, VERSION_EXACT
    return numeric, VERSION_FAMILY


def parse_tuple(version: str | None) -> tuple[int, ...] | None:
    """Numeric tuple for comparisons, or ``None`` when not parseable."""
    if not version:
        return None
    match = _VERSION_RE.match(str(version).strip())
    if not match:
        return None
    try:
        return tuple(int(part) for part in match.group(1).split("."))
    except ValueError:
        return None


def compare(a: str | None, b: str | None) -> int | None:
    """-1/0/1 like ``cmp``; ``None`` when either side is not comparable."""
    ta, tb = parse_tuple(a), parse_tuple(b)
    if ta is None or tb is None:
        return None
    length = max(len(ta), len(tb))
    ta += (0,) * (length - len(ta))
    tb += (0,) * (length - len(tb))
    return (ta > tb) - (ta < tb)


def same_family(a: str | None, b: str | None, *, depth: int = 2) -> bool | None:
    """True when both versions share the first ``depth`` components."""
    ta, tb = parse_tuple(a), parse_tuple(b)
    if ta is None or tb is None:
        return None
    return ta[:depth] == tb[:depth]


def in_range(version: str | None, introduced: str | None, fixed: str | None) -> bool | None:
    """Conservative range check for advisory matching.

    ``True`` only when ``version`` is parseable and provably inside
    ``[introduced, fixed)``; ``None`` whenever uncertain.
    """
    tv = parse_tuple(version)
    if tv is None:
        return None
    if introduced:
        cmp_intro = compare(version, introduced)
        if cmp_intro is None:
            return None
        if cmp_intro < 0:
            return False
    if fixed:
        cmp_fixed = compare(version, fixed)
        if cmp_fixed is None:
            return None
        if cmp_fixed >= 0:
            return False
    return True


def pick_best(current: dict | None, candidate: dict) -> dict:
    """Choose the more precise/confident of two version records.

    Order of preference: EXACT > FAMILY > RANGE > UNKNOWN; ties go to
    the higher confidence. Both records are kept in history — this
    only decides which one an observation displays.
    """
    rank = {VERSION_EXACT: 3, VERSION_FAMILY: 2, VERSION_RANGE: 1, VERSION_UNKNOWN: 0}
    if current is None:
        return candidate
    cur = (rank.get(current.get("precision"), 0), float(current.get("confidence") or 0))
    new = (rank.get(candidate.get("precision"), 0), float(candidate.get("confidence") or 0))
    return candidate if new > cur else current
