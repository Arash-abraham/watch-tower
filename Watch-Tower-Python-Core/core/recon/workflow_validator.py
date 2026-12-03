"""Pre-execution workflow definition validation (fail-closed)."""

from __future__ import annotations

import re
from typing import Any

from core.recon import policy_engine
from core.recon.models import (
    ACTIVE_STEP_TYPES, MAX_RETRY_LIMIT, STEP_TYPES, TRIGGER_TYPES,
)

KEY_RE = re.compile(r"\A[a-z0-9][a-z0-9-]{1,63}\Z")
ID_RE = re.compile(r"\A[a-z0-9][a-z0-9_.-]{0,63}\Z")
VERSION_RE = re.compile(r"\A\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?\Z")
NAME_MAX = 200
DESCRIPTION_MAX = 2000
MAX_STEPS = 50
TARGET_POLICIES = ("program_in_scope", "asset_ids", "custom_targets")
# Keys that would allow arbitrary command execution — always rejected.
FORBIDDEN_CONFIG_KEYS = {"command", "shell", "argv", "exec", "script", "binary_path", "path"}

_TOOL_STEPS = {
    "passive_subdomains", "collect_urls", "dns_resolve", "http_probe",
    "endpoint_discovery", "safe_checks",
}


def _step_tool(step: dict) -> str | None:
    config = step.get("config") or {}
    tool = step.get("tool") or config.get("tool")
    return str(tool).lower() if tool else None


def validate_definition(definition: dict, *, policy: dict | None = None,
                        available_tools: set[str] | None = None) -> list[str]:
    """Return a list of validation problems (empty = valid)."""
    problems: list[str] = []
    policy = policy or policy_engine.DEFAULT_POLICY

    if not isinstance(definition, dict):
        return ["definition must be an object"]

    key = definition.get("key") or definition.get("id")
    if not key or not KEY_RE.match(str(key)):
        problems.append("key must match ^[a-z0-9][a-z0-9-]{1,63}$")
    name = definition.get("name") or ""
    if not str(name).strip():
        problems.append("name is required")
    elif len(str(name)) > NAME_MAX:
        problems.append(f"name exceeds {NAME_MAX} characters")
    if len(str(definition.get("description") or "")) > DESCRIPTION_MAX:
        problems.append(f"description exceeds {DESCRIPTION_MAX} characters")
    version = str(definition.get("version") or "")
    if not VERSION_RE.match(version):
        problems.append("version must look like semver, e.g. 1.0.0")

    trigger = definition.get("trigger")
    if trigger not in TRIGGER_TYPES:
        problems.append(f"trigger must be one of {', '.join(TRIGGER_TYPES)}")

    # --- target selection ------------------------------------------------
    target = definition.get("target_selection") or {"policy": "program_in_scope"}
    selection = target.get("policy", "program_in_scope")
    if selection not in TARGET_POLICIES:
        problems.append(f"target_selection.policy must be one of {', '.join(TARGET_POLICIES)}")
    custom = target.get("targets") or []
    if selection == "custom_targets":
        if not isinstance(custom, list) or not custom:
            problems.append("custom_targets requires a non-empty targets list")
        elif len(custom) > int(policy.get("max_targets_per_execution", 200)):
            problems.append("custom_targets exceeds max_targets_per_execution")

    # --- steps -------------------------------------------------------------
    steps = definition.get("steps") or []
    if not isinstance(steps, list) or not steps:
        problems.append("at least one step is required")
        return problems
    if len(steps) > MAX_STEPS:
        problems.append(f"a workflow may have at most {MAX_STEPS} steps")

    seen_ids: set[str] = set()
    step_by_id: dict[str, dict] = {}
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            problems.append(f"step #{index + 1} must be an object")
            continue
        step_id = str(step.get("id") or "")
        if not ID_RE.match(step_id):
            problems.append(f"step #{index + 1}: id must match ^[a-z0-9][a-z0-9_.-]{{0,63}}$")
            continue
        if step_id in seen_ids:
            problems.append(f"duplicate step id {step_id!r}")
        seen_ids.add(step_id)
        step_by_id[step_id] = step

        step_type = step.get("type")
        if step_type not in STEP_TYPES:
            problems.append(f"step {step_id!r}: unsupported type {step_type!r}")

        config = step.get("config") or {}
        if not isinstance(config, dict):
            problems.append(f"step {step_id!r}: config must be an object")
            config = {}
        forbidden = FORBIDDEN_CONFIG_KEYS & set(config)
        if forbidden:
            problems.append(f"step {step_id!r}: config keys not allowed: {', '.join(sorted(forbidden))}")

        retry = step.get("retry") or {}
        if retry:
            attempts = retry.get("max_attempts", 0)
            if not isinstance(attempts, int) or attempts < 0 or attempts > MAX_RETRY_LIMIT:
                problems.append(f"step {step_id!r}: retry.max_attempts must be 0..{MAX_RETRY_LIMIT}")

        timeout = step.get("timeout_seconds")
        if timeout is not None and (not isinstance(timeout, (int, float))
                                    or timeout <= 0 or timeout > 3600):
            problems.append(f"step {step_id!r}: timeout_seconds must be within (0, 3600]")

        # --- tool & policy constraints --------------------------------------
        tool = _step_tool(step)
        if step_type in _TOOL_STEPS and tool:
            if not policy_engine.tool_allowed(policy, tool):
                problems.append(f"step {step_id!r}: tool {tool!r} is not allowed by the execution policy")
            elif available_tools is not None and tool not in available_tools \
                    and tool != "crtsh":
                # Missing tools are a *warning-level* fact in the health view,
                # but they must not silently pass validation for active steps.
                if step_type in ACTIVE_STEP_TYPES:
                    problems.append(f"step {step_id!r}: tool {tool!r} is not available")
        if step_type in ACTIVE_STEP_TYPES and not policy.get("active_recon_enabled"):
            problems.append(f"step {step_id!r}: active step but active_recon_enabled is false")
        if step_type == "safe_checks" and not policy.get("nuclei_enabled"):
            problems.append(f"step {step_id!r}: nuclei is disabled in the execution policy")
        if step_type in ACTIVE_STEP_TYPES and tool and tool not in policy_engine.DEFAULT_ALLOWED_TOOLS \
                and tool not in (policy.get("allowed_tools") or []):
            problems.append(f"step {step_id!r}: tool {tool!r} is not on the tool allowlist")

        # --- dependency wiring ------------------------------------------------
        depends_on = step.get("depends_on") or []
        if not isinstance(depends_on, list):
            problems.append(f"step {step_id!r}: depends_on must be a list")

    for step_id, step in step_by_id.items():
        for dep in step.get("depends_on") or []:
            if dep not in step_by_id:
                problems.append(f"step {step_id!r}: depends_on references unknown step {dep!r}")
            if dep == step_id:
                problems.append(f"step {step_id!r}: cannot depend on itself")

    if not _has_cycle(step_by_id):
        pass
    else:
        problems.append("step dependencies contain a cycle")

    # --- execution policy may only restrict the global policy -----------------
    overrides = definition.get("execution_policy") or {}
    if not isinstance(overrides, dict):
        problems.append("execution_policy must be an object")
    else:
        if _num(overrides.get("max_requests_per_second")) > _num(policy.get("max_requests_per_second")):
            problems.append("execution_policy cannot raise max_requests_per_second above the global policy")
        if _num(overrides.get("max_concurrency")) > _num(policy.get("max_concurrency")):
            problems.append("execution_policy cannot raise max_concurrency above the global policy")
        if _num(overrides.get("max_targets_per_execution")) > _num(policy.get("max_targets_per_execution")):
            problems.append("execution_policy cannot raise max_targets_per_execution above the global policy")
        if _num(overrides.get("max_workflow_duration_seconds")) > _num(policy.get("max_workflow_duration_seconds")):
            problems.append("execution_policy cannot raise max_workflow_duration_seconds above the global policy")
        redirects = _num((overrides.get("redirect_limit")))
        if redirects and redirects > _num(policy.get("redirect_limit")):
            problems.append("execution_policy cannot raise redirect_limit above the global policy")

    return problems


def _num(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _has_cycle(step_by_id: dict[str, dict]) -> bool:
    WHITE, GREY, BLACK = 0, 1, 2
    color = {step_id: WHITE for step_id in step_by_id}

    def visit(node):
        color[node] = GREY
        for dep in step_by_id[node].get("depends_on") or []:
            if dep not in color:
                continue
            if color[dep] == GREY:
                return True
            if color[dep] == WHITE and visit(dep):
                return True
        color[node] = BLACK
        return False

    return any(color[step_id] == WHITE and visit(step_id) for step_id in step_by_id)


def ordered_steps(definition: dict) -> list[dict]:
    """Topologically order steps; falls back to declaration order."""
    steps = list(definition.get("steps") or [])
    by_id = {str(step.get("id")): step for step in steps}
    ordered: list[dict] = []
    placed: set[str] = set()

    def place(step):
        step_id = str(step.get("id"))
        if step_id in placed:
            return
        for dep in step.get("depends_on") or []:
            if dep in by_id:
                place(by_id[dep])
        ordered.append(step)
        placed.add(step_id)

    for step in steps:
        place(step)
    return ordered


def merge_execution_policy(definition: dict, policy: dict) -> dict:
    """Workflow overrides may only narrow the global policy, never widen it."""
    merged = dict(policy)
    overrides = definition.get("execution_policy") or {}
    for key, value in overrides.items():
        if key in {"max_requests_per_second", "max_concurrency", "max_targets_per_execution",
                   "max_workflow_duration_seconds", "redirect_limit",
                   "connect_timeout_seconds", "read_timeout_seconds",
                   "max_response_bytes", "max_retries"}:
            ceiling = policy.get(key)
            if ceiling is not None and _num(value) <= _num(ceiling) and _num(value) > 0:
                merged[key] = value
    return merged
