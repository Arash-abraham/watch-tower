"""Scope & Change Intelligence Engine (Module 02).

Versioned, auditable scope monitoring on top of the existing Watch
Tower collection pipeline (sources -> normalizer -> programs) and the
Advanced Asset Intelligence engine (Module 01).

Design principles
-----------------
* **Immutable snapshots.** Every meaningful scope state is stored as a
  versioned snapshot that is never updated in place.
* **Deterministic hashing.** The same normalized scope produces the
  same hash regardless of provider response ordering.
* **Conservative evaluation.** ``*.example.com`` never matches the
  apex, an exact rule never matches subdomains, ambiguity returns
  ``CONFLICT``/``UNKNOWN`` — never ``IN_SCOPE``.
* **Failures are not removals.** A failed or incomplete collection
  never produces a destructive diff; it produces
  ``SCOPE_COLLECTION_FAILED`` and leaves the last snapshot current.
"""

from core.scope_intelligence.rules import parse_program_rules, rule_identity, scope_hash
from core.scope_intelligence.snapshots import SnapshotManager
from core.scope_intelligence.differ import diff_snapshots
from core.scope_intelligence.evaluator import ScopeEvaluator
from core.scope_intelligence.engine import ScopeIntelligenceEngine

__all__ = [
    "parse_program_rules",
    "rule_identity",
    "scope_hash",
    "SnapshotManager",
    "diff_snapshots",
    "ScopeEvaluator",
    "ScopeIntelligenceEngine",
]
