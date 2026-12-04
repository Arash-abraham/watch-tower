# Module 05 — Smart Reconnaissance & Workflow Orchestration

Watch Tower can now run **authorized, scope-gated, fully audited reconnaissance
workflows**: discovery, validation, enrichment and review of technology exposure
for assets you are explicitly authorized to test. It is designed so that
**nothing can widen your authorization** — scope rules, the execution policy and
the kill switch are enforced independently at every layer, and every decision is
written to an audit log.

> ⚠️ **Legal boundary.** This module automates work you are already authorized
> to do inside a bounty program's published scope. It never bypasses scope,
> never exploits, never brute-forces, never degrades availability, and never
> exfiltrates data. Template-based checks (nuclei) are off by default and can
> only run against explicitly configured, reviewed, allowlisted templates.

## Design principles

- **Scope is the law, evaluated per hop.** Active steps revalidate scope
  immediately before contacting a target (not at queue time). HTTP fetches
  re-authorize every redirect destination. Anything not `IN_SCOPE` is denied —
  fail closed.
- **Two independent enforcement layers.** The Laravel API enforces policy and
  the kill switch when runs are *requested*; the Python engine enforces them
  again when runs are *claimed and executed* (defense in depth — the CLI path
  gets the same guarantees without the API).
- **Bounded by policy, clamped by the engine.** Rate limits, concurrency,
  timeouts, response-size caps, target caps, port allowlists, redirect limits
  and per-program quotas are configurable, but the engine additionally clamps
  everything to hard maxima. Stored policy can only narrow the built-in hard
  limits, never widen them.
- **Evidence or nothing.** Findings carry the signals that produced them.
  Confidence values are capped; absence of evidence is not evidence of removal.
- **Atomic claiming.** Schedules and queued runs are claimed with atomic
  `find_one_and_update`-style operations — a restart never double-enqueues and
  never loses a queued run. Missed schedules fire at most once per pass (no
  backfill bursts).
- **Human-in-the-loop for risk.** Nuclei is disabled by default; the built-in
  `safe-security-checks` workflow is disabled by default; duplicating a
  workflow produces a *disabled* copy pending review.

## Architecture

```
Laravel API (enqueue/inspect/control)          Python engine (execute)
┌──────────────────────────────┐               ┌───────────────────────────────┐
│ /api/v2.1/workflows…         │               │ recon.py / monitor.py run_recon│
│ WorkflowRunsController       │  MongoDB      │ engine.claim_run()             │
│ WorkflowSchedulesController  │──────────────▶ │   policy + kill-switch check   │
│ kill-switch / policy / audit │  workflow_runs │   scope-gate authorize (per    │
└──────────────────────────────┘  steps/…       │   hop, fail closed)            │
                                                │   step_executor (16 handlers)  │
                                                │   adapters (crtsh, dnsx, …)    │
                                                │   artifacts → collections      │
                                                │   intelligence_events publish  │
                                                └───────────────────────────────┘
```

The Python engine owns execution (states, retries, timeouts, cancellation
between steps, artifact persistence, event publication). The Laravel API owns
management (catalog CRUD, execution requests, schedules, policy review,
kill-switch, audit queries). The Vue dashboard consumes the API. The CLI
(`recon.py`) exposes the engine for operators and runs inside `monitor.py`
(`--no-recon` opts out).

## Built-in workflow catalog

| Key | Trigger | Enabled by default | Purpose |
|---|---|---|---|
| `passive-asset-discovery` | MANUAL/SCHEDULED | ✅ | crtsh/subfinder/amass/findomain discovery → validate → store |
| `http-asset-enrichment` | MANUAL/SCHEDULED | ✅ | scope-validated httpx probing (internal prober fallback) |
| `endpoint-intelligence` | MANUAL/SCHEDULED | ✅ | gau/waybackurls + katana-style collection, normalized |
| `technology-refresh` | MANUAL/SCHEDULED | ✅ | Module 03 fingerprinting of in-scope assets |
| `safe-security-checks` | MANUAL | ❌ | nuclei with reviewed allowlisted templates — never runs without explicit policy opt-in |

Built-ins cannot be edited or deleted — duplicate them (the copy starts
**disabled** pending review).

## Step types

`scope_load` (program snapshot, fail-closed), `load_assets`,
`passive_subdomains`, `collect_urls`, `normalize`, `deduplicate`,
`scope_validate`, `dns_resolve`, `http_probe`, `endpoint_discovery`,
`technology_enrich`, `safe_checks`, `store_assets`, `publish_events`,
`notify`, `finalize`.

Steps declare `depends_on`; the engine executes in dependency order, enforces
per-step timeouts, retries failed steps (`retry.max_attempts` ≤ 5) and honors
cancellation/pause requests **between steps** (running tool processes are sent
SIGTERM by the kill switch / cancel with tracked PIDs).

## Execution & safety policy

Lives in `execution_policies` (`policy_id="default"`). Everything missing or
invalid falls back to the conservative built-in defaults — evaluation is
fail-closed. Key fields: `allowed_tools`, `allowed_active_tools`,
`active_recon_enabled` (default true, in-scope only), `nuclei_enabled`
(**default false**), `permitted_template_ids`, `permitted_template_categories`,
`max_requests_per_second` (default 2), `max_concurrency` (4),
`max_targets_per_execution` (200), `max_response_bytes`,
`connect/read_timeout_seconds`, `redirect_limit`, `allowed_ports`
(80/443/8080/8443), `excluded_targets`, `max_retries`,
`max_runs_per_program_per_hour` (10).

Effective policy = stored document merged over defaults; both layers clamp to
hard maxima. The dashboard shows the merged policy, the warnings it implies,
and an audit trail of every policy change (`POLICY_CHANGED` events, incl. a
mandatory audit entry whenever nuclei is enabled).

## Notifications

Reuses the platform notifier (Modules 01–04 digest). Completed/failed runs can
emit digested notifications (`notifications` per workflow: `on_success`,
`on_failure`, `on_discovery`, per-program mute, cooldown, priority floor).

## Kill switch

`recon_control` document `_id="global"`. Engaging it:

1. blocks new runs (API enqueue + engine claim),
2. marks PENDING/QUEUED/RUNNING runs `CANCELLED`,
3. sends SIGTERM to tracked tool PIDs (best effort, immediately),
4. writes a `KILL_SWITCH` audit entry.

Disengaging requires an explicit actor and writes another audit entry. Fails
closed: if the state document cannot be read, the engine treats the switch as
engaged.

## Audit trail

`execution_audit_logs` records every authorization decision, policy change,
schedule change, kill-switch action and run lifecycle event — `action`,
`run_id`, `workflow_id`, `program_id`, `actor`, `target`, `decision`,
`details`, `timestamp`. Query it via `GET /api/v2.1/recon/audit-logs` with
`action`, `decision`, `actor`, `program`, `run_id`, `since_hours`, `q` filters.

## CLI (Python)

```bash
python recon.py status           # engine + tools + queue overview
python recon.py list             # workflow catalog
python recon.py run KEY --source hackerone --slug example   # enqueue + run now
python recon.py process [--limit N]    # claim and execute queued runs
python recon.py due              # enqueue runs due from schedules
python recon.py runs [--status S]
python recon.py schedules
python recon.py cancel|pause|resume RUN_ID
python recon.py kill [--reason TEXT] / unkill
python recon.py policy           # show the effective execution policy
python recon.py tools [--check]  # adapter availability + versions
```

`monitor.py` invokes the recon pass each cycle (disable with `--no-recon`).

## REST API (Laravel, `/api/v2.1`, throttled)

**Workflows** — `GET /workflows` (filters: `enabled`, `trigger`, `builtin`,
`q`), `GET /workflows/statistics`, `GET /workflows/{id}`, `POST /workflows`,
`PATCH`, `DELETE` (built-ins refused), `POST /workflows/{id}/duplicate`
(starts disabled), `/enable`, `/disable`, `/validate` (server-side mirror of
the Python validator incl. forbidden config keys, nuclei gate, retry ≤ 5,
depends_on closure), `/preview` (resolves the exact target list without
executing), `/execute` (kill-switch check → duplicate-run dedup → per-program
hourly quota → enqueues a `QUEUED` run).

**Runs** — `GET /workflow-runs` (filters: `status`, `trigger`, `program`,
`workflow`, `since_hours`), `GET /workflow-runs/{id}`, `POST .../cancel`
(honored between steps), `.../pause`, `.../resume`, `GET .../steps`,
`GET .../artifacts`.

**Schedules** — `GET/POST /workflow-schedules`, `PATCH`, `DELETE`. Next-run is
computed identically to the Python scheduler (hourly/daily/weekly/5-field
cron, IANA timezone). Claims are atomic Python-side.

**Policy & tools** — `GET /recon/policy`, `PATCH /recon/policy` (narrowing
only; nuclei enablement is a dedicated audited action), `GET /recon/tools`,
`GET /recon/tools/health` (last snapshot recorded by the engine — never faked).

**Audit & artifacts** — `GET /recon/audit-logs`, `GET /recon/artifacts`
(filters: `artifact_type`, `program`, `run_id`, `asset_id`, `since_hours`).

**Kill switch** — `GET /recon/kill-switch`, `POST /recon/kill-switch`
`{reason}` (engage), `DELETE /recon/kill-switch` (disengage).

**Overview** — `GET /recon/overview` (totals, by-status, kill switch, recent
runs/discoveries), `GET /recon/statistics`.

## Data model (new collections, migration `2026_12_03_000005`)

`workflow_definitions`, `workflow_runs`, `workflow_steps` (unique
`run_id+index`), `workflow_artifacts`, `workflow_schedules` (unique
`workflow_id+program_id`), `execution_policies` (unique `policy_id`),
`execution_audit_logs`, `recon_tool_registry`, `recon_control`. Indexes are
created by the migration; `down()` intentionally does not drop collections.

## Built-in adapters & tool availability

`crtsh` (internal, read-only HTTPS), `subfinder`, `amass`, `findomain`, `gau`,
`waybackurls`, `dnsx`, `httpx`, `katana`, `nuclei` (gated). Missing binaries
never abort a workflow: the step warns and either falls back (internal prober
for http) or records `tool-unavailable`. Tool health is persisted by
`recon.py tools --check` / engine snapshots into `recon_tool_registry`.

## Testing

`Watch-Tower-Python-Core/tests/test_recon_engine.py` — 343 passing tests
covering policy evaluation, adapters (mocked subprocesses), the validator,
scope gate, step executor handlers, scheduling (cron evaluator), artifacts,
cancellation/pause/resume, recovery after crash, quota and dedup logic.

## What this module deliberately refuses to do

- Touch out-of-scope or non-public targets, cloud metadata endpoints, or
  non-HTTP(S) ports.
- Run nuclei without an explicit policy opt-in and an allowlisted template set.
- Widen limits via stored policy (clamped in both layers).
- Execute duplicate runs for the same workflow + program (dedup while active).
- Backfill missed schedules in a burst (fires once per schedule per pass).
- Fake tool health (API reports recorded snapshots; the engine probes).
