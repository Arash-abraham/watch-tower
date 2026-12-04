"""Provider abstraction for public bug bounty program intelligence.

Providers may only read **public** data via the same permitted interfaces
Watch Tower's collector already uses (the published platform datasets).
They must never authenticate into platforms, scrape private programs, or
bypass anti-bot controls. Rate limits and failures are surfaced, never
silently retried forever. Data absence is reported as ``UNAVAILABLE`` and
is never treated as confirmed absence of a program feature.
"""

from __future__ import annotations

import logging
from datetime import datetime

from core.diff import utcnow
from core.normalizer import NormalizationError, normalize_program

log = logging.getLogger(__name__)

UNAVAILABLE = "UNAVAILABLE"


class ProviderError(RuntimeError):
    pass


class BaseBountyProvider:
    """Normalized interface shared by all platform providers."""

    source = ""

    # -- fetching -----------------------------------------------------------
    def fetch_programs(self, *, timeout: int | None = None, retries: int | None = None) -> list[dict]:
        from core.sources import fetch_source

        try:
            return fetch_source(self.source, timeout=timeout, retries=retries)
        except Exception as exc:  # noqa: BLE001 - normalize every provider failure
            raise ProviderError(f"{self.source}: fetch failed: {exc}") from exc

    # -- normalization --------------------------------------------------------
    def parse_programs(self, raw_items: list[dict], *, now: datetime | None = None) -> list[dict]:
        now = now or utcnow()
        programs = []
        for item in raw_items:
            try:
                programs.append(normalize_program(self.source, item))
            except NormalizationError as exc:
                log.warning("skipping unparseable %s program: %s", self.source, exc)
        return programs

    # -- normalized interface (per spec §3) ----------------------------------
    @staticmethod
    def reward_info(program: dict) -> dict:
        """Reward intelligence from the stored normalized document.

        Distinguishes maximum *advertised* bounty from actual payouts —
        no payout data is available from public datasets, ever.
        """
        meta = dict(program.get("meta") or {})
        min_bounty = _number(meta.get("min_bounty") or meta.get("min_payout"))
        max_bounty = _number(meta.get("max_bounty") or meta.get("max_payout"))
        currency = meta.get("currency")
        offers_bounties = meta.get("offers_bounties")
        return {
            "min_bounty": min_bounty,
            "max_bounty": max_bounty,
            "currency": currency,
            "offers_bounties": (None if offers_bounties is None else bool(offers_bounties)),
            "managed": meta.get("managed"),
            "max_advertised_bounty": _number(meta.get("max_payout") or meta.get("max_bounty")),
            "max_is_advertised_not_expected": True,
            "reward_categories": UNAVAILABLE,   # platforms do not publish the full ladder publicly
            "reward_policy": None,
            "special_conditions": None,
            "last_reward_policy_change": None,
            "source": f"{program.get('source')} public dataset",
            "retrieved_at": now_iso(),
        }

    @staticmethod
    def policy_info(program: dict) -> dict:
        meta = dict(program.get("meta") or {})
        safe_harbor = meta.get("safe_harbor")
        return {
            "safe_harbor": safe_harbor if safe_harbor else None,
            "offers_bounties": (None if meta.get("offers_bounties") is None else bool(meta.get("offers_bounties"))),
            "managed": meta.get("managed"),
            "allows_bounty_splitting": meta.get("allows_bounty_splitting"),
            "allows_disclosure": meta.get("allows_disclosure"),
            "submission_state": meta.get("submission_state") or meta.get("status"),
            "confidentiality": meta.get("confidentiality"),
            # The public dataset does not publish full rules/restrictions — recorded
            # explicitly as unavailable rather than guessed.
            "rules": UNAVAILABLE,
            "testing_restrictions": UNAVAILABLE,
            "prohibited_activities": UNAVAILABLE,
            "disclosure_policy": UNAVAILABLE,
            "rate_limit_guidance": UNAVAILABLE,
            "authentication_requirements": UNAVAILABLE,
            "special_testing_instructions": UNAVAILABLE,
            "program_url": program.get("program_url"),
            "source": f"{program.get('source')} public dataset",
            "retrieved_at": now_iso(),
        }

    @staticmethod
    def program_status(program: dict) -> dict:
        raw = (program.get("meta") or {}).get("status") or (program.get("meta") or {}).get("submission_state")
        if raw is None:
            raw = "OPEN" if program.get("active", True) else "INACTIVE"
        return {
            "status": str(raw).upper(),
            "active": bool(program.get("active", True)),
            "visibility": (program.get("meta") or {}).get("public", True),
            "source": f"{program.get('source')} public dataset",
            "retrieved_at": now_iso(),
        }

    @staticmethod
    def detect_changes(previous: dict | None, current: dict, *, now: datetime | None = None) -> list[dict]:
        """Reward/policy/status diffs. Returns a list of change dicts (may be empty)."""
        now = now or utcnow()
        changes: list[dict] = []
        if previous is None:
            return changes

        def _bounty(doc: dict):
            meta = doc.get("meta") or {}
            return (_number(meta.get("min_bounty") or meta.get("min_payout")),
                    _number(meta.get("max_bounty") or meta.get("max_payout")),
                    meta.get("currency"))

        if _bounty(previous) != _bounty(current):
            changes.append({"change_type": "REWARD_POLICY_CHANGED",
                            "previous": dict(zip(("min_bounty", "max_bounty", "currency"), _bounty(previous))),
                            "current": dict(zip(("min_bounty", "max_bounty", "currency"), _bounty(current))),
                            "recorded_at": now})
        if (previous.get("active") != current.get("active")):
            changes.append({"change_type": "PROGRAM_STATUS_CHANGED",
                            "previous": previous.get("active"), "current": current.get("active"),
                            "recorded_at": now})
        prev_meta, cur_meta = previous.get("meta") or {}, current.get("meta") or {}
        for key in ("safe_harbor", "submission_state", "offers_bounties", "managed"):
            if prev_meta.get(key) != cur_meta.get(key):
                changes.append({"change_type": "POLICY_CHANGED", "field": key,
                                "previous": prev_meta.get(key), "current": cur_meta.get(key),
                                "recorded_at": now})
        return changes

    @staticmethod
    def disclosure_references(program: dict) -> list[dict]:
        """Public disclosure references only; the dataset publishes none -> empty."""
        return []


def _number(value):
    if value is None:
        return None
    if isinstance(value, dict):  # yeswehack/intigriti may nest {amount, currency}
        value = value.get("amount") or value.get("value") or value.get("max") or value.get("min")
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def now_iso() -> str:
    return utcnow().isoformat()
