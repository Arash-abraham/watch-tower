"""Structured audit trail for authorization decisions and admin actions."""

from __future__ import annotations

import logging
from typing import Any

from core.diff import utcnow
from core.recon.store import EXECUTION_AUDIT_LOGS

log = logging.getLogger(__name__)

# Secrets must never land in the audit log.
_SENSITIVE_KEYS = {"token", "secret", "password", "api_key", "apikey", "authorization", "cookie"}


def _redact(details: Any) -> Any:
    if isinstance(details, dict):
        cleaned = {}
        for key, value in details.items():
            if str(key).lower() in _SENSITIVE_KEYS:
                cleaned[key] = "[redacted]"
            else:
                cleaned[key] = _redact(value)
        return cleaned
    if isinstance(details, list):
        return [_redact(item) for item in details][:100]
    if isinstance(details, str):
        return details[:2000]
    return details


def audit(db, action: str, *, run_id=None, step_id=None, workflow_id=None,
          program_id=None, actor: str = "system", target: str | None = None,
          decision: str | None = None, details: dict | None = None, now=None) -> None:
    """Append one audit entry. Never raises — audit must not break execution."""
    try:
        db[EXECUTION_AUDIT_LOGS].insert_one({
            "action": action,
            "run_id": run_id,
            "step_id": step_id,
            "workflow_id": workflow_id,
            "program_id": program_id,
            "actor": actor,
            "target": target,
            "decision": decision,
            "details": _redact(details or {}),
            "timestamp": now or utcnow(),
        })
    except Exception:  # noqa: BLE001
        log.exception("failed to write recon audit log (action=%s)", action)
