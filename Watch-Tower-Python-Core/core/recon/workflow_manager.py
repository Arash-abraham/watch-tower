"""Workflow definition management: CRUD, preview, execution enqueue."""

from __future__ import annotations

import copy
import logging
from datetime import timedelta
from typing import Any

from core.diff import utcnow
from core.recon import policy_engine, workflow_validator
from core.recon.adapters import default_adapters
from core.recon.audit_logger import audit
from core.recon.models import (
    AUDIT_DEFINITION_CHANGED, AUDIT_DUPLICATE_SUPPRESSED, AUDIT_RUN_CREATED,
    RUN_QUEUED, RUN_ACTIVE_STATUSES, run_doc,
)
from core.recon.store import WORKFLOW_DEFINITIONS, WORKFLOW_RUNS
from core.recon import kill_switch

log = logging.getLogger(__name__)


class WorkflowError(ValueError):
    pass


def list_definitions(db, *, include_disabled: bool = True, include_builtin: bool = True) -> list[dict]:
    query: dict = {}
    if not include_disabled:
        query["enabled"] = True
    if not include_builtin:
        query["builtin_key"] = None
    return list(db[WORKFLOW_DEFINITIONS].find(query).sort([("builtin_key", 1), ("key", 1)]))


def get_definition(db, workflow_id) -> dict | None:
    from bson import ObjectId

    try:
        oid = ObjectId(str(workflow_id))
    except Exception:  # noqa: BLE001
        oid = None
    conditions = [{"key": str(workflow_id)}, {"builtin_key": str(workflow_id)}]
    if oid is not None:
        conditions.append({"_id": oid})
    return db[WORKFLOW_DEFINITIONS].find_one({"$or": conditions})


def create_definition(db, payload: dict, *, actor: str = "system") -> dict:
    policy = policy_engine.load_policy(db)
    available = _available_tools()
    definition = _normalize_payload(payload)
    definition["builtin_key"] = None
    problems = workflow_validator.validate_definition(definition, policy=policy,
                                                      available_tools=available)
    if problems:
        raise WorkflowError("; ".join(problems))
    now = utcnow()
    definition.update({"schema_version": 1, "created_at": now, "updated_at": now,
                       "created_by": actor, "enabled": bool(definition.get("enabled", True))})
    try:
        result = db[WORKFLOW_DEFINITIONS].insert_one(definition)
    except Exception as exc:  # duplicate key
        raise WorkflowError(f"a workflow with key {definition.get('key')!r} version "
                            f"{definition.get('version')!r} already exists") from exc
    definition["_id"] = result.inserted_id
    audit(db, AUDIT_DEFINITION_CHANGED, workflow_id=result.inserted_id, actor=actor,
          decision="CREATED", details={"key": definition.get("key")})
    return definition


def update_definition(db, workflow_id, payload: dict, *, actor: str = "system") -> dict:
    existing = get_definition(db, workflow_id)
    if existing is None:
        raise WorkflowError("workflow not found")
    if existing.get("builtin_key"):
        raise WorkflowError("built-in workflows cannot be edited; duplicate the workflow instead")
    merged = copy.deepcopy(existing)
    for key, value in (payload or {}).items():
        if key in {"_id", "created_at", "created_by", "builtin_key"}:
            continue
        merged[key] = value
    merged.pop("_id", None)
    policy = policy_engine.load_policy(db)
    problems = workflow_validator.validate_definition(merged, policy=policy,
                                                      available_tools=_available_tools())
    if problems:
        raise WorkflowError("; ".join(problems))
    merged["updated_at"] = utcnow()
    merged["updated_by"] = actor
    db[WORKFLOW_DEFINITIONS].update_one({"_id": existing["_id"]}, {"$set": merged})
    audit(db, AUDIT_DEFINITION_CHANGED, workflow_id=existing["_id"], actor=actor,
          decision="UPDATED", details={"key": merged.get("key")})
    return get_definition(db, existing["_id"]) or merged


def duplicate_definition(db, workflow_id, *, actor: str = "system") -> dict:
    existing = get_definition(db, workflow_id)
    if existing is None:
        raise WorkflowError("workflow not found")
    copy_doc = copy.deepcopy(existing)
    copy_doc.pop("_id", None)
    base_key = str(existing.get("key") or "workflow")
    copy_doc["key"] = _unique_key(db, f"{base_key}-copy")
    copy_doc["name"] = f"{existing.get('name', 'Workflow')} (copy)"[:200]
    copy_doc["builtin_key"] = None
    copy_doc["enabled"] = False  # duplicates start disabled: an explicit review gate
    now = utcnow()
    copy_doc["created_at"] = now
    copy_doc["updated_at"] = now
    copy_doc["created_by"] = actor
    result = db[WORKFLOW_DEFINITIONS].insert_one(copy_doc)
    audit(db, AUDIT_DEFINITION_CHANGED, workflow_id=result.inserted_id, actor=actor,
          decision="DUPLICATED", details={"source": str(existing.get("_id")), "key": copy_doc["key"]})
    copy_doc["_id"] = result.inserted_id
    return copy_doc


def set_enabled(db, workflow_id, enabled: bool, *, actor: str = "system") -> dict:
    existing = get_definition(db, workflow_id)
    if existing is None:
        raise WorkflowError("workflow not found")
    db[WORKFLOW_DEFINITIONS].update_one(
        {"_id": existing["_id"]},
        {"$set": {"enabled": bool(enabled), "updated_at": utcnow(), "updated_by": actor}})
    audit(db, AUDIT_DEFINITION_CHANGED, workflow_id=existing["_id"], actor=actor,
          decision="ENABLED" if enabled else "DISABLED", details={"key": existing.get("key")})
    return get_definition(db, workflow_id)


def delete_definition(db, workflow_id, *, actor: str = "system") -> bool:
    existing = get_definition(db, workflow_id)
    if existing is None:
        return False
    if existing.get("builtin_key"):
        raise WorkflowError("built-in workflows cannot be deleted")
    db[WORKFLOW_DEFINITIONS].delete_one({"_id": existing["_id"]})
    audit(db, AUDIT_DEFINITION_CHANGED, workflow_id=existing["_id"], actor=actor,
          decision="DELETED", details={"key": existing.get("key")})
    return True


def validate_workflow(db, payload_or_id) -> dict:
    payload = payload_or_id if isinstance(payload_or_id, dict) and "steps" in payload_or_id \
        else get_definition(db, payload_or_id)
    if payload is None:
        raise WorkflowError("workflow not found")
    policy = policy_engine.load_policy(db)
    problems = workflow_validator.validate_definition(payload, policy=policy,
                                                      available_tools=_available_tools())
    return {"valid": not problems, "problems": problems}


def preview_targets(db, workflow_id_or_payload, *, program: dict | None = None) -> dict:
    """Resolve the target list for a workflow without executing anything."""
    from core.recon.target_validator import normalize_host

    payload = workflow_id_or_payload if isinstance(workflow_id_or_payload, dict) \
        else get_definition(db, workflow_id_or_payload)
    if payload is None:
        raise WorkflowError("workflow not found")
    selection = (payload.get("target_selection") or {}).get("policy", "program_in_scope")
    policy = policy_engine.load_policy(db)
    cap = int((payload.get("execution_policy") or {}).get("max_targets_per_execution")
              or policy.get("max_targets_per_execution") or 200)

    targets: list[dict] = []
    if selection == "custom_targets":
        for raw in (payload.get("target_selection") or {}).get("targets") or []:
            host = normalize_host(raw)
            if host:
                targets.append({"target": host, "asset_type": "SUBDOMAIN", "source": "custom"})
    elif selection == "asset_ids":
        from bson import ObjectId
        ids = []
        for raw in (payload.get("target_selection") or {}).get("asset_ids") or []:
            try:
                ids.append(ObjectId(str(raw)))
            except Exception:  # noqa: BLE001
                continue
        for asset in db["assets"].find({"_id": {"$in": ids}}).limit(cap):
            targets.append({"target": asset.get("canonical_value"),
                            "asset_type": asset.get("asset_type", "SUBDOMAIN"),
                            "asset_id": asset["_id"], "source": "inventory",
                            "scope_status": asset.get("scope_status")})
    else:  # program_in_scope — Module 01 inventory as the source of truth
        program_id = (program or {}).get("_id")
        query: dict = {"asset_type": {"$in": ["DOMAIN", "SUBDOMAIN"]}, "status": "active"}
        if program_id is not None:
            query["program_ids"] = program_id
        for asset in db["assets"].find(query).limit(cap * 2):  # filter by scope below
            if asset.get("scope_status") != "IN_SCOPE":
                continue
            targets.append({"target": asset.get("canonical_value"),
                            "asset_type": asset.get("asset_type", "SUBDOMAIN"),
                            "asset_id": asset["_id"], "source": "inventory",
                            "scope_status": "IN_SCOPE"})
            if len(targets) >= cap:
                break
    return {
        "selection": selection,
        "cap": cap,
        "count": len(targets),
        "targets": targets[:50],  # preview sample; execution uses the full set
        "truncated_preview": len(targets) > 50,
    }


def enqueue_run(db, workflow_id, *, program: dict | None = None, program_id=None,
                owner: str = "system", trigger: str = "MANUAL",
                scheduled_for=None, idempotency_key: str | None = None,
                actor: str = "system") -> dict:
    """Create a QUEUED run (or return the active run for the same key)."""
    if kill_switch.is_engaged(db):
        raise WorkflowError("the recon kill switch is engaged — new runs are not accepted")
    definition = get_definition(db, workflow_id)
    if definition is None:
        raise WorkflowError("workflow not found")
    if not definition.get("enabled", True):
        raise WorkflowError("workflow is disabled")
    target_program_id = program_id or (program or {}).get("_id")

    # Per-program execution quota (default 10 runs per rolling hour).
    policy = policy_engine.load_policy(db)
    quota = int(policy.get("max_runs_per_program_per_hour", 10))
    if target_program_id is not None and quota > 0:
        since = utcnow() - timedelta(hours=1)
        recent = db[WORKFLOW_RUNS].count_documents(
            {"program_id": target_program_id, "created_at": {"$gte": since}})
        if recent >= quota:
            raise WorkflowError(
                f"per-program execution quota exceeded ({quota} runs per hour)")

    key = idempotency_key or f"manual:{definition['_id']}:{target_program_id}:{utcnow():%Y%m%d%H%M%S}"

    if idempotency_key:
        existing = db[WORKFLOW_RUNS].find_one(
            {"idempotency_key": idempotency_key, "status": {"$in": list(RUN_ACTIVE_STATUSES)}})
        if existing is not None:
            audit(db, AUDIT_DUPLICATE_SUPPRESSED, run_id=existing["_id"],
                  workflow_id=definition["_id"], program_id=target_program_id,
                  actor=actor, decision="SUPPRESSED",
                  details={"idempotency_key": idempotency_key})
            existing["deduplicated"] = True
            return existing

    doc = run_doc(workflow_id=definition["_id"],
                  workflow_key=definition.get("builtin_key") or definition.get("key"),
                  program_id=target_program_id, owner=owner, trigger=trigger,
                  idempotency_key=key, scheduled_for=scheduled_for)
    doc["status"] = RUN_QUEUED
    result = db[WORKFLOW_RUNS].insert_one(doc)
    doc["_id"] = result.inserted_id
    audit(db, AUDIT_RUN_CREATED, run_id=result.inserted_id, workflow_id=definition["_id"],
          program_id=target_program_id, actor=actor, decision="QUEUED",
          details={"trigger": trigger, "idempotency_key": key})
    return doc


def _available_tools() -> set[str]:
    try:
        return {name for name, adapter in default_adapters().items()
                if adapter.check_available().get("installed")}
    except Exception:  # noqa: BLE001
        return set()


def _unique_key(db, base: str) -> str:
    base = base[:56] + "-" if not base.endswith("-") else base[:57]
    candidate = (base + "1")[:64]
    counter = 1
    while db[WORKFLOW_DEFINITIONS].find_one({"key": candidate, "builtin_key": None}):
        counter += 1
        candidate = f"{base}{counter}"[:64]
    return candidate


def _normalize_payload(payload: dict) -> dict:
    definition = dict(payload or {})
    definition.pop("_id", None)
    if "id" in definition and "key" not in definition:
        definition["key"] = definition.pop("id")
    definition["steps"] = [
        {**step, "config": dict(step.get("config") or {})}
        for step in definition.get("steps") or []
    ]
    return definition
