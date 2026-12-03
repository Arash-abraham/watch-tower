"""Scope Authorization Gate — the single authorization choke point.

Every active operation in this module funnels through here, immediately
before it happens:

1. latest known scope snapshot is loaded for the program (Module 02 rules),
2. the target is evaluated with Module 02's ScopeEvaluator,
3. active operations require an unambiguous ``IN_SCOPE`` decision —
   UNKNOWN, CONFLICT and OUT_OF_SCOPE are all denied (fail closed),
4. DNS resolutions are validated: every resolved address must be public,
   non-private, non-reserved and not a cloud-metadata endpoint. A
   resolution that cannot be verified is denied,
5. redirect destinations are re-authorized hop by hop (scheme, port,
   host scope and resolved IPs for the new host),
6. every decision is written to ``execution_audit_logs``.

A discovered subdomain is never assumed authorized merely because its
parent is in scope — wildcard semantics come from Module 02's evaluator,
which never matches an apex against a wildcard and never matches
unlisted subdomains.
"""

from __future__ import annotations

import ipaddress
import logging
from typing import Callable, Iterable

from core.diff import utcnow
from core.scope_intelligence.evaluator import ScopeEvaluator
from core.scope_intelligence.models import SCOPE_IN
from core.scope_intelligence.store import SCOPE_SNAPSHOTS
from core.recon.models import AUDIT_SCOPE_DECISION
from core.recon.audit_logger import audit
from core.recon import target_validator

log = logging.getLogger(__name__)


class ScopeAuthorizationError(PermissionError):
    """Raised when an operation is not authorized by program scope."""


def default_resolver(hostname: str) -> list[str]:
    """Resolve via dnspython. Raises on failure (fail closed)."""
    import dns.resolver  # dnspython is a hard dependency of the collector

    resolver = dns.resolver.Resolver(configure=True)
    resolver.lifetime = 5.0
    resolver.timeout = 3.0
    answers = resolver.resolve(hostname, "A", raise_on_no_answer=False)
    ips = [str(a) for a in answers]
    try:
        answers6 = resolver.resolve(hostname, "AAAA", raise_on_no_answer=False)
        ips.extend(str(a) for a in answers6)
    except Exception:  # noqa: BLE001 - AAAA is best effort
        pass
    return ips


def latest_scope_evaluator(db, program_id) -> ScopeEvaluator | None:
    """Build an evaluator from the newest stored snapshot, else None."""
    if program_id is None:
        return None
    snapshot = db[SCOPE_SNAPSHOTS].find_one(
        {"program_id": program_id}, sort=[("version_number", -1)])
    if not snapshot:
        return None
    return ScopeEvaluator.from_snapshot(snapshot)


class ScopeAuthorizationGate:
    def __init__(self, db, program: dict, *, resolver: Callable[[str], Iterable[str]] | None = None,
                 snapshot: dict | None = None):
        self.db = db
        self.program = program or {}
        self.program_id = self.program.get("_id")
        self.resolver = resolver or default_resolver
        if snapshot is not None:
            self.snapshot = snapshot
            self.evaluator = ScopeEvaluator.from_snapshot(snapshot)
        else:
            self.evaluator = latest_scope_evaluator(db, self.program_id)
            self.snapshot = db[SCOPE_SNAPSHOTS].find_one(
                {"program_id": self.program_id}, sort=[("version_number", -1)]) \
                if self.evaluator is not None else None

    # -- low-level decisions -----------------------------------------------
    def evaluate(self, asset: str, asset_type: str = "SUBDOMAIN") -> dict:
        if self.evaluator is None:
            decision = {
                "asset": asset, "asset_type": asset_type,
                "scope_status": "UNKNOWN",
                "reason": "no scope snapshot is available for this program — denied (fail closed)",
                "scope_version": None,
                "matching_rule": None, "excluding_rule": None,
                "rule_type": None, "evidence": {},
            }
            self._record(decision, operation="evaluate", target=asset)
            return decision
        return self.evaluator.evaluate(asset, asset_type)

    def _record(self, decision: dict, *, operation: str, target: str, run_id=None) -> None:
        status = decision.get("scope_status")
        audit(
            self.db, AUDIT_SCOPE_DECISION,
            run_id=run_id, program_id=self.program_id,
            target=target,
            decision=status,
            details={
                "operation": operation,
                "scope_version": decision.get("scope_version"),
                "reason": decision.get("reason"),
                "rule_type": decision.get("rule_type"),
            },
        )

    def assert_public_ips(self, host: str, ips: Iterable[str]) -> list[str]:
        addresses = [str(ip) for ip in (ips or [])]
        if not addresses:
            raise ScopeAuthorizationError(f"DNS resolution for {host!r} returned no addresses — denied")
        for ip in addresses:
            if ip in target_validator.METADATA_ENDPOINTS:
                raise ScopeAuthorizationError(f"{host!r} resolves to cloud-metadata address {ip} — denied")
            if not target_validator.is_public_ip(ip):
                raise ScopeAuthorizationError(f"{host!r} resolves to non-public address {ip} — denied")
        return addresses

    # -- authorization entry points ------------------------------------------
    def authorize(self, target: str, asset_type: str = "SUBDOMAIN", *,
                  operation: str, run_id=None, require_in_scope: bool = True,
                  resolve: bool = False) -> dict:
        """Authorize ``target`` for ``operation``. Returns the decision dict.

        Raises ScopeAuthorizationError when the operation is not allowed.
        """
        normalized = target_validator.normalize_host(target) \
            if asset_type in {"DOMAIN", "SUBDOMAIN", "HOSTNAME"} else (target or "").strip().lower()
        if not normalized:
            self._record({"scope_status": "UNKNOWN", "reason": "target could not be normalized"},
                         operation=operation, target=str(target), run_id=run_id)
            raise ScopeAuthorizationError(f"target {target!r} could not be normalized — denied")

        decision = self.evaluate(normalized, asset_type)
        self._record(decision, operation=operation, target=normalized, run_id=run_id)
        status = decision.get("scope_status")

        if require_in_scope and status != SCOPE_IN:
            raise ScopeAuthorizationError(
                f"active operation denied for {normalized!r}: scope status is {status} "
                f"({decision.get('reason')})")

        if resolve and asset_type in {"DOMAIN", "SUBDOMAIN", "HOSTNAME"}:
            try:
                ips = list(self.resolver(normalized))
            except Exception as exc:  # noqa: BLE001 - fail closed
                raise ScopeAuthorizationError(
                    f"DNS resolution for {normalized!r} failed ({exc}) — denied") from exc
            self.assert_public_ips(normalized, ips)
            decision = dict(decision)
            decision["resolved_ips"] = ips
        return decision

    def authorize_url(self, url: str, *, operation: str, run_id=None,
                      resolve: bool = True, policy=None,
                      port: int | None = None) -> dict:
        """Authorize one absolute URL (used per redirect hop as well)."""
        parsed = target_validator.split_url(url)
        if parsed is None:
            self._record({"scope_status": "UNKNOWN", "reason": "unparseable or non-http(s) URL"},
                         operation=operation, target=str(url)[:300], run_id=run_id)
            raise ScopeAuthorizationError(f"URL {url!r} could not be parsed — denied")

        from core.recon import policy_engine
        effective_policy = policy or {}
        if not policy_engine.check_port(effective_policy, parsed["port"]):
            raise ScopeAuthorizationError(
                f"port {parsed['port']} is not allowed by the execution policy — denied")
        exclusion = policy_engine.check_target(effective_policy, parsed["host"])
        if exclusion:
            raise ScopeAuthorizationError(f"{exclusion} — denied")

        asset_type = "IP" if _is_ip(parsed["host"]) else "SUBDOMAIN"
        decision = self.authorize(parsed["host"], asset_type, operation=operation,
                                  run_id=run_id, resolve=resolve)
        decision = dict(decision)
        decision["url"] = f"{parsed['scheme']}://{parsed['host']}:{parsed['port']}{parsed['path']}"
        decision["port"] = parsed["port"]
        return decision


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False
