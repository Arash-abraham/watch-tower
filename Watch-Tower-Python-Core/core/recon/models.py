"""Constants and data model for the Recon Automation Engine (Module 05).

Design decisions
----------------
* Workflows are versioned, validated *before* execution and stored in
  ``workflow_definitions``. Built-in workflows are seeded on every engine
  start (idempotent by ``builtin_key``) and cannot be edited in place --
  duplicate them to customise.
* Executions live in ``workflow_runs``; per-step records in
  ``workflow_steps``; evidence references in ``workflow_artifacts``.
  Raw tool stdout is never stored unbounded: artifacts carry capped
  inline records or truncation markers.
* Authorization is fail-closed: the Scope Authorization Gate must
  authorize every target immediately before any tool touches it.
* Canonical change events are published into ``intelligence_events``
  through Module 04's canonical model so they correlate and score
  exactly like native Module 04 events.
"""

from __future__ import annotations

SCHEMA_VERSION = 1

# --- run lifecycle ------------------------------------------------------------
RUN_PENDING = "PENDING"
RUN_QUEUED = "QUEUED"
RUN_RUNNING = "RUNNING"
RUN_PAUSED = "PAUSED"
RUN_COMPLETED = "COMPLETED"
RUN_COMPLETED_WITH_WARNINGS = "COMPLETED_WITH_WARNINGS"
RUN_FAILED = "FAILED"
RUN_CANCELLED = "CANCELLED"
RUN_STATUSES = (
    RUN_PENDING, RUN_QUEUED, RUN_RUNNING, RUN_PAUSED,
    RUN_COMPLETED, RUN_COMPLETED_WITH_WARNINGS, RUN_FAILED, RUN_CANCELLED,
)
RUN_ACTIVE_STATUSES = (RUN_PENDING, RUN_QUEUED, RUN_RUNNING, RUN_PAUSED)
RUN_TERMINAL_STATUSES = (RUN_COMPLETED, RUN_COMPLETED_WITH_WARNINGS, RUN_FAILED, RUN_CANCELLED)

# --- step lifecycle -------------------------------------------------------------
STEP_PENDING = "PENDING"
STEP_RUNNING = "RUNNING"
STEP_COMPLETED = "COMPLETED"
STEP_COMPLETED_WITH_WARNINGS = "COMPLETED_WITH_WARNINGS"
STEP_FAILED = "FAILED"
STEP_SKIPPED = "SKIPPED"
STEP_CANCELLED = "CANCELLED"
STEP_STATUSES = (
    STEP_PENDING, STEP_RUNNING, STEP_COMPLETED, STEP_COMPLETED_WITH_WARNINGS,
    STEP_FAILED, STEP_SKIPPED, STEP_CANCELLED,
)

# --- triggers --------------------------------------------------------------------
TRIGGER_MANUAL = "MANUAL"
TRIGGER_SCHEDULED = "SCHEDULED"
TRIGGER_EVENT = "EVENT"
TRIGGER_TYPES = (TRIGGER_MANUAL, TRIGGER_SCHEDULED, TRIGGER_EVENT)

# --- schedules --------------------------------------------------------------------
SCHEDULE_HOURLY = "hourly"
SCHEDULE_DAILY = "daily"
SCHEDULE_WEEKLY = "weekly"
SCHEDULE_CRON = "cron"
SCHEDULE_TYPES = (SCHEDULE_HOURLY, SCHEDULE_DAILY, SCHEDULE_WEEKLY, SCHEDULE_CRON)

# --- step types ----------------------------------------------------------------------
STEP_LOAD_SCOPE = "load_scope"
STEP_LOAD_ASSETS = "load_assets"
STEP_PASSIVE_SUBDOMAINS = "passive_subdomains"
STEP_COLLECT_URLS = "collect_urls"
STEP_NORMALIZE = "normalize"
STEP_DEDUPLICATE = "deduplicate"
STEP_SCOPE_VALIDATE = "scope_validate"
STEP_DNS_RESOLVE = "dns_resolve"
STEP_HTTP_PROBE = "http_probe"
STEP_ENDPOINT_DISCOVERY = "endpoint_discovery"
STEP_TECHNOLOGY_ENRICH = "technology_enrich"
STEP_SAFE_CHECKS = "safe_checks"
STEP_STORE_ASSETS = "store_assets"
STEP_UPDATE_ASSETS = "update_assets"
STEP_PUBLISH_EVENTS = "publish_events"
STEP_NOTIFY = "notify"

STEP_TYPES = (
    STEP_LOAD_SCOPE, STEP_LOAD_ASSETS, STEP_PASSIVE_SUBDOMAINS, STEP_COLLECT_URLS,
    STEP_NORMALIZE, STEP_DEDUPLICATE, STEP_SCOPE_VALIDATE, STEP_DNS_RESOLVE,
    STEP_HTTP_PROBE, STEP_ENDPOINT_DISCOVERY, STEP_TECHNOLOGY_ENRICH,
    STEP_SAFE_CHECKS, STEP_STORE_ASSETS, STEP_UPDATE_ASSETS,
    STEP_PUBLISH_EVENTS, STEP_NOTIFY,
)
# Steps that talk to (or through) the network. All of them are gated by the
# Scope Authorization Gate immediately before execution.
ACTIVE_STEP_TYPES = (
    STEP_DNS_RESOLVE, STEP_HTTP_PROBE, STEP_ENDPOINT_DISCOVERY,
    STEP_TECHNOLOGY_ENRICH, STEP_SAFE_CHECKS,
)

# --- built-in workflows --------------------------------------------------------------
BUILTIN_PASSIVE_ASSET_DISCOVERY = "passive-asset-discovery"
BUILTIN_HTTP_ASSET_ENRICHMENT = "http-asset-enrichment"
BUILTIN_ENDPOINT_INTELLIGENCE = "endpoint-intelligence"
BUILTIN_TECHNOLOGY_REFRESH = "technology-refresh"
BUILTIN_SAFE_SECURITY_CHECKS = "safe-security-checks"
BUILTIN_WORKFLOW_KEYS = (
    BUILTIN_PASSIVE_ASSET_DISCOVERY, BUILTIN_HTTP_ASSET_ENRICHMENT,
    BUILTIN_ENDPOINT_INTELLIGENCE, BUILTIN_TECHNOLOGY_REFRESH,
    BUILTIN_SAFE_SECURITY_CHECKS,
)

# --- module 04 canonical event types emitted by this module ---------------------------
EVENT_ENDPOINT_DISCOVERED = "ENDPOINT_DISCOVERED"
EVENT_HTTP_SERVICE_DISCOVERED = "HTTP_SERVICE_DISCOVERED"
EVENT_HTTP_SERVICE_CHANGED = "HTTP_SERVICE_CHANGED"
EVENT_SAFE_CHECK_FINDING = "SAFE_CHECK_FINDING"
EVENT_URL_OBSERVED = "URL_OBSERVED"
RECON_EVENT_TYPES = (
    EVENT_ENDPOINT_DISCOVERED, EVENT_HTTP_SERVICE_DISCOVERED,
    EVENT_HTTP_SERVICE_CHANGED, EVENT_SAFE_CHECK_FINDING, EVENT_URL_OBSERVED,
)

# --- artifacts --------------------------------------------------------------------------
ARTIFACT_SUBDOMAINS = "subdomains"
ARTIFACT_DNS_RECORDS = "dns_records"
ARTIFACT_HTTP_SERVICES = "http_services"
ARTIFACT_URLS = "urls"
ARTIFACT_ENDPOINTS = "endpoints"
ARTIFACT_TECHNOLOGIES = "technologies"
ARTIFACT_SAFE_CHECK_FINDINGS = "safe_check_findings"
ARTIFACT_TYPES = (
    ARTIFACT_SUBDOMAINS, ARTIFACT_DNS_RECORDS, ARTIFACT_HTTP_SERVICES,
    ARTIFACT_URLS, ARTIFACT_ENDPOINTS, ARTIFACT_TECHNOLOGIES,
    ARTIFACT_SAFE_CHECK_FINDINGS,
)
# Hard caps so a single run can never grow collections without bound.
MAX_ARTIFACTS_PER_RUN = 100
MAX_ARTIFACT_RECORDS = 500
MAX_ARTIFACT_INLINE_BYTES = 64 * 1024

# --- audit actions ------------------------------------------------------------------------
AUDIT_RUN_CREATED = "WORKFLOW_RUN_CREATED"
AUDIT_RUN_STARTED = "WORKFLOW_RUN_STARTED"
AUDIT_RUN_COMPLETED = "WORKFLOW_RUN_COMPLETED"
AUDIT_RUN_FAILED = "WORKFLOW_RUN_FAILED"
AUDIT_RUN_CANCELLED = "WORKFLOW_RUN_CANCELLED"
AUDIT_RUN_PAUSED = "WORKFLOW_RUN_PAUSED"
AUDIT_RUN_RESUMED = "WORKFLOW_RUN_RESUMED"
AUDIT_SCOPE_DECISION = "SCOPE_DECISION"
AUDIT_TOOL_EXECUTION = "TOOL_EXECUTION"
AUDIT_POLICY_DENIAL = "POLICY_DENIAL"
AUDIT_KILL_SWITCH = "KILL_SWITCH"
AUDIT_DEFINITION_CHANGED = "WORKFLOW_DEFINITION_CHANGED"
AUDIT_SCHEDULE_ENQUEUED = "SCHEDULE_ENQUEUED"
AUDIT_DUPLICATE_SUPPRESSED = "DUPLICATE_RUN_SUPPRESSED"

# --- execution defaults (conservative) ------------------------------------------------------
DEFAULT_MAX_TARGETS = 200
DEFAULT_MAX_REQUESTS_PER_SECOND = 2.0
DEFAULT_MAX_CONCURRENCY = 4
DEFAULT_MAX_WORKFLOW_SECONDS = 1800
DEFAULT_MAX_RESPONSE_BYTES = 1_000_000
DEFAULT_CONNECT_TIMEOUT = 5
DEFAULT_READ_TIMEOUT = 10
DEFAULT_REDIRECT_LIMIT = 5
DEFAULT_ALLOWED_PORTS = (80, 443, 8080, 8443)
DEFAULT_MAX_RETRIES = 2
MAX_RETRY_LIMIT = 5


def run_doc(*, workflow_id, workflow_key, program_id, owner, trigger,
            idempotency_key=None, scheduled_for=None, now=None) -> dict:
    """Build a fresh ``workflow_runs`` document."""
    from core.diff import utcnow

    now = now or utcnow()
    return {
        "schema_version": SCHEMA_VERSION,
        "workflow_id": workflow_id,
        "workflow_key": workflow_key,
        "program_id": program_id,
        "owner": owner or "system",
        "trigger": trigger,
        "idempotency_key": idempotency_key,
        "scheduled_for": scheduled_for,
        "status": RUN_QUEUED,
        "current_step": None,
        "progress": 0.0,
        "target_count": 0,
        "succeeded_targets": 0,
        "failed_targets": 0,
        "discovered_assets": 0,
        "artifact_count": 0,
        "error_summary": None,
        "errors": [],
        "warnings": [],
        "cancel_requested": False,
        "pause_requested": False,
        "active_pids": [],
        "recovery_count": 0,
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "finished_at": None,
    }


def step_doc(*, run_id, step_id, step_type, name, index, depends_on, now=None) -> dict:
    from core.diff import utcnow

    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "step_id": step_id,
        "step_type": step_type,
        "name": name,
        "index": index,
        "depends_on": list(depends_on or []),
        "status": STEP_PENDING,
        "input_summary": {},
        "output_summary": {},
        "retry_count": 0,
        "error": None,
        "started_at": None,
        "finished_at": None,
        "duration_ms": None,
        "created_at": now or utcnow(),
    }
