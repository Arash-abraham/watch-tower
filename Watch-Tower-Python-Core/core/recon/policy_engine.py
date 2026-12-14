"""Centralized execution & safety policy engine.

Policies live in the ``execution_policies`` collection (document
``policy_id="default"``). Anything missing or invalid falls back to the
conservative built-in defaults below — evaluation is fail-closed:
if the policy document cannot be loaded we enforce the *defaults*,
never "no policy".

Defaults are deliberately conservative: passive tools only, low request
rates, small concurrency, short timeouts, no Nuclei, no outbound
redirects beyond 5 hops, standard web ports only.
"""

from __future__ import annotations

import logging
from typing import Any

from core.recon.models import (
    DEFAULT_ALLOWED_PORTS, DEFAULT_CONNECT_TIMEOUT, DEFAULT_MAX_CONCURRENCY,
    DEFAULT_MAX_REQUESTS_PER_SECOND, DEFAULT_MAX_RESPONSE_BYTES,
    DEFAULT_MAX_TARGETS, DEFAULT_MAX_WORKFLOW_SECONDS, DEFAULT_READ_TIMEOUT,
    DEFAULT_REDIRECT_LIMIT,
)
from core.recon.store import EXECUTION_POLICIES

log = logging.getLogger(__name__)

POLICY_DEFAULT_ID = "default"

# Tools allowed to run at all (passive tools are permitted by default;
# active tools must also pass the active-recon gate in the workflow).
DEFAULT_ALLOWED_TOOLS = (
    "crtsh", "subfinder", "amass", "findomain",
    "gau", "waybackurls",
    "dnsx", "httpx", "katana",
)
# Tools that perform active probing. httpx/katana/dnsx are "active" in the
# sense that they touch the target; they are allowed for IN_SCOPE assets
# under the request limits below. Nuclei is never allowed by default.
DEFAULT_ACTIVE_TOOLS = ("dnsx", "httpx", "katana")
DEFAULT_PERMITTED_TEMPLATE_CATEGORIES = ("info-disclosure", "misconfig", "tech")

DEFAULT_POLICY: dict[str, Any] = {
    "policy_id": POLICY_DEFAULT_ID,
    "allowed_tools": list(DEFAULT_ALLOWED_TOOLS),
    "allowed_active_tools": list(DEFAULT_ACTIVE_TOOLS),
    "active_recon_enabled": True,   # active probing of IN_SCOPE assets by authorized workflows
    "nuclei_enabled": False,        # hard default: Nuclei disabled for active execution
    "permitted_template_categories": list(DEFAULT_PERMITTED_TEMPLATE_CATEGORIES),
    "permitted_template_ids": [],   # empty = no templates permitted until explicitly configured
    "max_requests_per_second": DEFAULT_MAX_REQUESTS_PER_SECOND,
    "max_concurrency": DEFAULT_MAX_CONCURRENCY,
    "max_workflow_duration_seconds": DEFAULT_MAX_WORKFLOW_SECONDS,
    "max_targets_per_execution": DEFAULT_MAX_TARGETS,
    "max_response_bytes": DEFAULT_MAX_RESPONSE_BYTES,
    "connect_timeout_seconds": DEFAULT_CONNECT_TIMEOUT,
    "read_timeout_seconds": DEFAULT_READ_TIMEOUT,
    "redirect_limit": DEFAULT_REDIRECT_LIMIT,
    "allowed_ports": list(DEFAULT_ALLOWED_PORTS),
    "excluded_targets": [],
    "max_retries": 2,
    "max_runs_per_program_per_hour": 10,
    "scheduling_restrictions": {"min_interval_minutes": 15},
}

_INTEGER_KEYS = {
    "max_requests_per_second",  # float actually; coerced below
    "max_concurrency", "max_workflow_duration_seconds", "max_targets_per_execution",
    "max_response_bytes", "connect_timeout_seconds", "read_timeout_seconds",
    "redirect_limit", "max_retries", "max_runs_per_program_per_hour",
}


def _coerce(raw: dict) -> dict:
    policy = dict(DEFAULT_POLICY)
    for key, value in (raw or {}).items():
        if key not in DEFAULT_POLICY and key not in {"policy_id", "description", "updated_at", "updated_by"}:
            continue  # unknown keys are ignored, never widen the policy surface
        current = policy.get(key)
        if isinstance(current, bool):
            policy[key] = bool(value) if value is not None else current
        elif isinstance(current, (int, float)) and not isinstance(current, bool):
            try:
                coerced = float(value)
                if coerced <= 0:
                    continue  # invalid: keep conservative default
                policy[key] = int(coerced) if isinstance(current, int) and not isinstance(current, float) else coerced
            except (TypeError, ValueError):
                continue
        elif isinstance(current, list):
            if isinstance(value, list):
                if key == "allowed_ports":
                    ports = []
                    for item in value:
                        try:
                            port = int(item)
                        except (TypeError, ValueError):
                            continue
                        if 1 <= port <= 65535:
                            ports.append(port)
                    policy[key] = ports or list(DEFAULT_ALLOWED_PORTS)
                else:
                    policy[key] = [str(item)[:128] for item in value][:500]
        else:
            policy[key] = value
    return policy


def load_policy(db) -> dict:
    """Load the effective policy (stored doc merged over conservative defaults)."""
    try:
        doc = db[EXECUTION_POLICIES].find_one({"policy_id": POLICY_DEFAULT_ID})
    except Exception:  # noqa: BLE001 - fail closed to defaults
        log.exception("failed to load execution policy; enforcing built-in defaults")
        return dict(DEFAULT_POLICY)
    if not doc:
        return dict(DEFAULT_POLICY)
    return _coerce(doc)


def save_policy(db, updates: dict, *, updated_by: str = "system", now=None) -> dict:
    """Persist a policy override. Unknown keys are dropped, values coerced."""
    from core.diff import utcnow

    policy = _coerce({**load_policy(db), **(updates or {})})
    policy["policy_id"] = POLICY_DEFAULT_ID
    policy["updated_at"] = now or utcnow()
    policy["updated_by"] = updated_by
    db[EXECUTION_POLICIES].update_one(
        {"policy_id": POLICY_DEFAULT_ID}, {"$set": policy}, upsert=True)
    return policy


def tool_allowed(policy: dict, tool: str) -> bool:
    return tool in (policy.get("allowed_tools") or [])


def active_tool_allowed(policy: dict, tool: str) -> bool:
    return tool in (policy.get("allowed_active_tools") or []) and tool_allowed(policy, tool)


def check_target(policy: dict, target: str) -> str | None:
    """Return a denial reason if the target is excluded, else None."""
    normalized = (target or "").strip().lower().rstrip(".")
    for excluded in policy.get("excluded_targets") or []:
        candidate = str(excluded).strip().lower().rstrip(".")
        if not candidate:
            continue
        if normalized == candidate or normalized.endswith("." + candidate):
            return f"target matches excluded policy entry {excluded!r}"
    return None


def check_port(policy: dict, port: int | None) -> bool:
    if port is None:
        return True
    return int(port) in (policy.get("allowed_ports") or list(DEFAULT_ALLOWED_PORTS))


def nuclei_decision(policy: dict, template_id: str, category: str | None = None) -> tuple[bool, str]:
    """Fail-closed decision for a single Nuclei template."""
    if not policy.get("nuclei_enabled"):
        return False, "nuclei is disabled in the execution policy"
    ids = policy.get("permitted_template_ids") or []
    if template_id not in ids:
        return False, f"template {template_id!r} is not in the permitted template allowlist"
    categories = policy.get("permitted_template_categories") or []
    if category and categories and category not in categories:
        return False, f"template category {category!r} is not permitted"
    return True, "permitted"
