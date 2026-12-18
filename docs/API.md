# Watch Tower API reference

Base URL: `http://localhost:8000/api`

All endpoints return JSON. Collections are paginated with Laravel's standard
envelope:

```json
{
  "data": [ /* items */ ],
  "links": { "first": "...", "last": "...", "prev": null, "next": "..." },
  "meta": { "current_page": 1, "last_page": 5, "per_page": 15, "total": 67 }
}
```

Rate limit: 120 requests per minute per IP (`429` when exceeded); the login
endpoint is limited to 10 requests per minute.

Authentication: every `/api/v2.1/**` endpoint **except**
`POST /api/v2.1/auth/login` requires `Authorization: Bearer <token>` with the
`api` ability (Sanctum token ability). See
[Authentication & access grants](#authentication--access-grants) below.

---

## Health

### `GET /api/health`

```json
{
  "status": "ok",
  "service": "watch-tower-api",
  "version": "2.1",
  "mongo": true,
  "error": null,
  "time": "2026-10-31T08:12:44+00:00"
}
```

Returns `503` with `"status": "degraded"` when MongoDB is unreachable.

---

## Stats

### `GET /api/v2.1/stats`

```json
{
  "data": {
    "programs": 947,
    "active_programs": 946,
    "scopes": 48400,
    "changes": 951,
    "changes_24h": 4,
    "changes_7d": 951,
    "conflicts": 12,
    "last_run": {
      "id": "6712...",
      "source": "intigriti",
      "status": "success",
      "started_at": "2026-10-31T08:00:00+00:00",
      "finished_at": "2026-10-31T08:00:02+00:00",
      "duration_ms": 1980,
      "stats": { "inserted": 0, "updated": 2, "changes": 2 }
    },
    "sources": [
      {
        "source": "bugcrowd",
        "programs": 297,
        "active_programs": 297,
        "changes_24h": 2,
        "last_run": { "...": "same shape as last_run above" }
      }
    ],
    "schedule_interval": 1800,
    "notifications": { "telegram": false, "discord": false },
    "generated_at": "2026-10-31T08:12:44+00:00"
  }
}
```

### `GET /api/v2.1/sources`

Same `sources` array as above, without the surrounding counters.

---

## Programs

### `GET /api/v2.1/programs`

Query parameters:

| Name | Type | Default | Notes |
|---|---|---|---|
| `q` | string | — | Case-insensitive match on name, URL, in-scope and out-of-scope assets |
| `source` | enum | — | `bugcrowd`, `hackerone`, `yeswehack`, `intigriti`, `local` |
| `active` | `1` / `0` | — | Filter on the program state |
| `bounty_only` | bool | `false` | Only programs that offer bounties |
| `conflicts_only` | bool | `false` | Only programs with in/out-scope overlaps |
| `sort` | enum | `name` | `name`, `updated`, `source` |
| `direction` | enum | `asc` | `asc`, `desc` |
| `page` | int | `1` | |
| `per_page` | int | `15` | Max 100 |

Item shape:

```json
{
  "id": "6712f0c1a1b2c3d4e5f60718",
  "source": "bugcrowd",
  "slug": "tesla",
  "name": "Tesla",
  "url": "https://bugcrowd.com/engagements/tesla",
  "active": true,
  "scopes": ["*.tesla.com", "*.teslamotors.com"],
  "out_of_scope": ["https://shop.tesla.com/"],
  "scope_details": {
    "in": [{ "target": "*.tesla.com", "type": "wildcard" }],
    "out": [{ "target": "https://shop.tesla.com/", "type": "website" }]
  },
  "conflicts": [],
  "meta": { "allows_disclosure": true, "managed": false, "max_payout": 15000 },
  "first_seen_at": "2026-10-30T21:31:00+00:00",
  "last_synced_at": "2026-10-31T08:00:00+00:00"
}
```

### `GET /api/v2.1/programs/{id}`

Returns `{ "data": { ...program } }` or `404`.

### `POST /api/v2.1/programs`

Creates a program with `source = "local"` (the collector never touches these).

```json
{
  "program_name": "Acme Internal",
  "program_url": "https://example.com/security",
  "scopes": ["*.acme.test", "api.acme.test"],
  "out_of_scope": ["status.acme.test"],
  "meta": { "owner": "security-team" }
}
```

Validation: `program_name` required (max 200), `program_url` must be a URL,
scope arrays max 5000 entries. `409` when a local program with the same slug
exists.

### `PUT /api/v2.1/programs/{id}`

Same fields, all optional. The slug is regenerated when `program_name` changes
and `conflicts` is recalculated.

### `DELETE /api/v2.1/programs/{id}`

`204 No Content`.

---

## Changes (alerts)

### `GET /api/v2.1/changes`

| Name | Type | Default | Notes |
|---|---|---|---|
| `q` | string | — | Match on target or program name |
| `source` | enum | — | Source filter |
| `type` | enum | — | `program_added`, `program_removed`, `scope_added`, `scope_removed`, `out_scope_added`, `out_scope_removed`, `conflict` |
| `program` | string | — | Program slug |
| `since` | ISO date | — | `detected_at >= since` |
| `notified` | `1` / `0` | — | True once all channels queued for the change confirm delivery; false also includes alerts that were never queued |
| `page`, `per_page` | int | `1`, `25` | |

```json
{
  "id": "6712f0c1a1b2c3d4e5f60719",
  "source": "bugcrowd",
  "program": { "slug": "tesla", "name": "Tesla" },
  "type": "scope_added",
  "scope": "in",
  "target": "api.tesla.com",
  "asset_type": "api",
  "detected_at": "2026-10-31T08:00:00+00:00",
  "notified": true
}
```

### `GET /api/v2.1/changes/count`

```json
{ "data": { "total": 951, "last_24h": 4, "last_7d": 951, "unnotified": 0 } }
```

---

## Subdomains

Read-only historical observations from manual passive discovery. An observation
is not evidence that a hostname resolves, is live, or remains in scope.

### `GET /api/v2.1/subdomains`

Filters: `source` (program platform), `program` (program slug), `q` (hostname
substring), `provider` (observation source ID such as `crtsh`), `page`, `per_page`.
Results are sorted by most recent collection first. The `observations` object maps
source IDs to ISO timestamps when Watch Tower collected the name, not when the
provider first saw it. Older records can have an empty `observations` object.

### `GET /api/v2.1/subdomains/{id}`

Returns the same resource as a list item, wrapped in `{ "data": ... }`, or `404`.

```json
{
  "data": {
    "id": "6712f0c1a1b2c3d4e5f60718",
    "host": "api.example.com",
    "source": "hackerone",
    "program": "example",
    "observations": { "crtsh": "2026-11-19T09:00:00.000+00:00" },
    "resolved": false,
    "ip": null,
    "first_seen_at": "2026-11-19T09:00:00+00:00",
    "last_seen_at": "2026-11-19T09:00:00+00:00"
  }
}
```

The program resource has `discovery: null` before its first recorded run. A saved
summary carries `status` (`complete`, `partial`, `failed`, `no_scope`, or `blocked_scope`),
`finished_at`, `roots`, `hosts` (distinct accepted names), `failures` (failed
provider/root attempts), `limited` (provider/root attempts truncated by a page or result cap),
and `providers` keyed by collector ID (e.g. `subfinder`, `crtsh`, `commoncrawl`).
Each path reports `hosts`, `exclusive_hosts` (names no other selected path returned),
`succeeded`, `failures`, and `limited` (root counts). A limited response can still be
counted as a successful request, while the overall run is reported as `partial`.

---

## Asset Intelligence

Unified asset inventory written by the Asset Intelligence Engine
(Module 01). All endpoints are read-only except discovery job
creation/cancellation. Full module documentation (schema, providers,
security model): [`ASSET_INTELLIGENCE.md`](ASSET_INTELLIGENCE.md).

### `GET /api/v2.1/assets`

Filters: `type` (asset type), `scope` (`IN_SCOPE`, `OUT_OF_SCOPE`,
`UNKNOWN`, `PENDING_REVIEW`, `CONFLICT`), `status` (`ACTIVE`,
`INACTIVE`, `UNREACHABLE`, `UNKNOWN`), `provider`, `program`
(program id), `q` (canonical value substring), `sort`
(`first_seen`, `last_seen`, `type`, `value`, `scope`, `confidence`),
`direction`, `page`, `per_page`.

```json
{
  "data": [
    {
      "id": "6750f0c1a1b2c3d4e5f60718",
      "asset_type": "SUBDOMAIN",
      "canonical_value": "api.example.com",
      "display_value": "api.example.com",
      "status": "ACTIVE",
      "scope_status": "IN_SCOPE",
      "confidence": 0.9,
      "providers": ["crtsh", "subfinder"],
      "program_ids": ["6712f0c1a1b2c3d4e5f60711"],
      "metadata": {},
      "first_seen": "2026-12-01T10:00:00+00:00",
      "last_seen": "2026-12-03T04:00:00+00:00"
    }
  ],
  "links": { "...": "..." },
  "meta": { "...": "..." }
}
```

### `GET /api/v2.1/assets/statistics`

Global KPIs: totals, scope/type distributions, unique domain/IP/ASN
counts, certificate and technology counts, 15 most recent events.

### `GET /api/v2.1/assets/{id}`

One asset, or `404`. Sub-resources (each paginated where applicable):

- `/assets/{id}/history` — event timeline
- `/assets/{id}/relationships` — edges plus the endpoint assets in one response
- `/assets/{id}/observations` — append-only provider observations
- `/assets/{id}/technologies` — technology observations
- `/assets/{id}/certificates` — linked certificates
- `/assets/{id}/dns` — DNS history (`record_type` filter)

### `GET /api/v2.1/programs/{id}/assets`

Assets associated with one program (`type`, `scope`, `status`, `q`
filters). `/programs/{id}/assets/statistics` returns per-program KPIs.

### Discovery jobs

- `GET /api/v2.1/discovery/jobs` — filters: `status`, `program`.
- `GET /api/v2.1/discovery/jobs/{id}` — one job.
- `POST /api/v2.1/discovery/jobs` — body:
  `{ "program_id": "...", "target": "example.com", "providers": ["crtsh"] }`.
  The target must be an explicit wildcard in-scope root of the program
  and every provider must be on the passive allowlist. Creation is
  idempotent: `201` for a new job, `200` with the existing job when the
  same program/target/providers combination was already queued.
- `POST /api/v2.1/discovery/jobs/{id}/cancel` — cancels a `QUEUED` or
  `RUNNING` job; `409` for finished jobs.
- `GET /api/v2.1/discovery/sources` — provider success/failure counters.

Jobs are executed by the Python collector (`asset_intel.py`), which
honours cancellation between providers.

### Relationships

- `GET /api/v2.1/relationships` — edge list (`type`, `provider` filters).
- `GET /api/v2.1/relationships/graph?asset_id=...&depth=2&limit=150&type=...` —
  bounded BFS around one asset (`depth` ≤ 3, `limit` ≤ 300). Returns
  `nodes`, `edges` and a `truncated` flag; the server never returns an
  unlimited graph.

### Asset events

- `GET /api/v2.1/asset-events` — filters: `event_type`, `asset`,
  `program`, `since`.
- `GET /api/v2.1/asset-events/statistics` — totals plus per-type
  24h/7d counters.

### Inventories

- `GET /api/v2.1/certificates` — `q` (CN/SAN/fingerprint),
  `expiring_days`. `GET /api/v2.1/certificates/{id}` for one record.
- `GET /api/v2.1/dns-records` — `hostname` (exact), `record_type`, `q`.
- `GET /api/v2.1/technologies` — `category`, `q`.

---

## Scope & Change Intelligence

Versioned program scope, change events, conservative evaluation and
impact analysis (see [`SCOPE_INTELLIGENCE.md`](SCOPE_INTELLIGENCE.md)
for semantics). All scope data is produced by the Python engine; the
API is read-only except for audited refresh requests, evaluations and
conflict resolutions.

### Program scope

- `GET /api/v2.1/programs/{id}/scope` (alias `…/scope/current`) —
  latest immutable snapshot with normalized rules; `include_raw=1`
  adds the raw provider scope.
- `GET /api/v2.1/programs/{id}/scope/rules` — paginated rules of the
  program. Filters: `inclusion`, `rule_type`, `active`, `q`.
- `GET /api/v2.1/programs/{id}/scope/versions` — version history
  (lightweight, no rule payload).
- `GET /api/v2.1/programs/{id}/scope/versions/{v}` — one snapshot.
- `GET /api/v2.1/programs/{id}/scope/compare?from=1&to=2` — rule-level
  diff (added/removed/modified, expansion/restriction counts) plus the
  engine-detected change events for that version pair.
- `GET /api/v2.1/programs/{id}/scope/impact` — impact reports.
- `POST /api/v2.1/programs/{id}/scope/refresh` — queue a refresh
  request for the collector (idempotent; audited; `201` new / `200`
  already queued).

### Scope changes

- `GET /api/v2.1/scope-changes` — filters: `event_type`, `priority`,
  `impact`, `program`, `source`, `since`, `q`; `sort=priority` ranks
  by score.
- `GET /api/v2.1/scope-changes/statistics` — totals, 24h/7d counters,
  by type/priority/impact.
- `GET /api/v2.1/scope-changes/{id}` — one event with its stored
  `priority_factors`.
- `GET /api/v2.1/scope-changes/{id}/impact` — the impact report of the
  event's version pair (may be `null` while queued).

### Evaluation

- `POST /api/v2.1/scope/evaluate` — body `{program_id, asset,
  asset_type?}`; returns `scope_status`, matching/excluding rule and a
  human-readable reason. Conservative semantics (wildcard excludes the
  apex, exact excludes subdomains, ambiguity → `CONFLICT`, no match →
  `UNKNOWN`). `409` when the program has no snapshot yet.
- `POST /api/v2.1/scope/evaluate/batch` — `assets: [{asset,
  asset_type?}, …]`, max 500.

### Collection health, rules, conflicts

- `GET /api/v2.1/scope-collection/jobs` — filters: `status`, `source`,
  `scope` (`source` | `program` | `refresh_request`), `program`.
- `GET /api/v2.1/scope-collection/jobs/statistics` — per-source health.
- `GET /api/v2.1/scope-rules` — cross-program explorer; filters:
  `inclusion`, `rule_type`, `source`, `program`, `active`, `valid`,
  `q`; `sort=value|last_seen`.
- `GET /api/v2.1/scope-rules/statistics` — rule totals by type.
- `GET /api/v2.1/scope-conflicts` — unresolved by default
  (`resolved=true` for history).
- `POST /api/v2.1/scope-conflicts/{id}/resolve` — body `{resolution,
  actor}`; appends to `scope_audit_logs`; `409` if already resolved.

---

## Technology Intelligence

Evidence-backed technology detection, change events, scope-gated
fingerprint jobs and advisory reference data (see
[`TECHNOLOGY_INTELLIGENCE.md`](TECHNOLOGY_INTELLIGENCE.md) for
semantics). Exposure labels are review signals, **not** confirmed
vulnerabilities; every exposure payload carries that disclaimer.

### Catalog & observations

- `GET /api/v2.1/technologies/catalog` — filters: `category`, `q`.
- `GET /api/v2.1/technologies/categories` — the 12-category taxonomy.
- `GET /api/v2.1/technologies/statistics` — catalog/observation
  totals, by category/status/exposure label, top technologies.
- `GET /api/v2.1/technologies/observations` — filters: `category`,
  `status` (`ACTIVE|STALE|REMOVED`), `label`, `technology`, `program`,
  `q`, `min_confidence`; each row carries evidence,
  providers, version precision and the exposure block.
- `GET /api/v2.1/technologies/signatures` — loaded signature pack
  (read-only; filters: `category`, `provider`, `q`).
- `GET /api/v2.1/technologies/providers` — provider health
  (configured/available, consecutive failures, last success).
- `GET /api/v2.1/technologies/{id}` — one catalog entry.
- `GET /api/v2.1/technologies/{id}/advisories` — reference advisories
  for that technology.

### Per asset / program

- `GET /api/v2.1/assets/{id}/technology-observations` — current
  observations of one asset.
- `GET /api/v2.1/assets/{id}/technology-history` — version timeline.
- `GET /api/v2.1/assets/{id}/technology-events` — change events.
- `GET /api/v2.1/assets/{id}/technology-exposure` — labelled
  observations with `meta.disclaimer`.
- `POST /api/v2.1/assets/{id}/fingerprint` — queue an ASSET
  fingerprint job (body: optional `priority` 0–100). `201` new, `200`
  with `meta.created=false` when an identical job is already
  QUEUED/RUNNING. Scope is re-checked at execution time, never
  trusted from queue time.
- `GET /api/v2.1/programs/{id}/technologies` — aggregated per-program
  inventory; filters: `category`, `status`.
- `GET /api/v2.1/programs/{id}/technology-statistics`.
- `POST /api/v2.1/programs/{id}/fingerprint` — queue a PROGRAM job
  covering the program's IN_SCOPE subdomains (same dedupe contract).

### Jobs, events, advisories

- `GET /api/v2.1/fingerprinting/jobs` — filters: `status`,
  `job_type` (`ASSET|PROGRAM`), `program`, `asset`.
- `GET /api/v2.1/fingerprinting/jobs/statistics`.
- `GET /api/v2.1/fingerprinting/jobs/{id}`.
- `POST /api/v2.1/fingerprinting/jobs/{id}/cancel` — only
  QUEUED/RUNNING jobs; otherwise `409`.
- `GET /api/v2.1/technology-events` — filters: `event_type`,
  `priority`, `technology`, `program`, `asset`.
- `GET /api/v2.1/technology-events/statistics`.
- `GET /api/v2.1/technology-events/{id}`.
- `GET /api/v2.1/technology-advisories` — filters: `technology`,
  `source`; responses include `meta.disclaimer`.

The legacy `GET /api/v2.1/technologies` list and
`GET /api/v2.1/assets/{id}/technologies` endpoints are unchanged.

---

## Smart Intelligence

Cross-module change detection and prioritization (see
[`INTELLIGENCE_ENGINE.md`](INTELLIGENCE_ENGINE.md)). Priority scores
rank investigation effort — they are **not** exploitability and never
grant authorization.

### Overview & events

- `GET /api/v2.1/intelligence/overview` — KPIs, open incidents by
  priority, 7-day category distribution, top incidents.
- `GET /api/v2.1/intelligence/statistics` — totals by source module
  and incident status.
- `GET /api/v2.1/intelligence/events` — unified feed; filters:
  `event_category`, `event_type`, `source_module`, `program`, `asset`,
  `noise` (flagged noise view), `dead_letters`, `since_hours`, `q`.
  Rows carry provenance (`source_collection`/`source_id`), occurrence
  counters, noise reason and scope status at event time.
- `GET /api/v2.1/intelligence/events/statistics`,
  `GET /api/v2.1/intelligence/events/{id}`.

### Incidents

- `GET /api/v2.1/intelligence/incidents` — filters: `status`,
  `priority`, `category`, `program`, `assigned_to`, `open_only`, `q`.
- `POST /api/v2.1/intelligence/incidents` — manual incident (audited,
  tagged `manual`, never auto-notifies).
- `GET /api/v2.1/intelligence/incidents/{id}` — includes impact and
  the full `score_explanation` (factors, weights, model version).
- `PATCH /api/v2.1/intelligence/incidents/{id}` — title, tags,
  `add_note`, or `status` (validated transition; invalid ⇒ `409`).
- `POST …/{id}/acknowledge|resolve|dismiss|assign` — audited
  lifecycle; resolving/dismissing never deletes events.
- `GET …/{id}/history` — status history + audit log.
- `GET …/{id}/related-events`, `GET …/{id}/recommendations`
  (safe review steps + authorization note; most restrictive observed
  scope status wins).
- `POST …/{id}/feedback` — body `{feedback_type, comment?, user_id?}`;
  feedback tunes personal preferences only, never global scoring.

### Transparency & preferences

- `GET /api/v2.1/intelligence/correlations` — why events were grouped.
- `GET /api/v2.1/intelligence/scoring-model` — factor definitions,
  weights, bands, principles, model version.
- `GET /api/v2.1/intelligence/scoring-rules` — recent stored
  calculations (reproducibility).
- `GET|PATCH /api/v2.1/intelligence/preferences` — priority floor,
  digest frequency, reversible mutes (`clear_mutes`).

## Smart Reconnaissance

Authorized, scope-gated, audited recon automation (see
[`RECON.md`](RECON.md)). Execution happens in the Python engine; the
API enqueues, inspects and controls. Everything is fail-closed:
out-of-scope targets are denied, nuclei requires the policy opt-in,
and the kill switch blocks all new work.

### Overview

- `GET /api/v2.1/recon/overview` — totals, runs by status, kill-switch
  state, recent runs and recon-published discovery events.
- `GET /api/v2.1/recon/statistics` — runs by trigger, artifacts by
  type, audit-action count.

### Workflows

- `GET /api/v2.1/workflows` — catalog; filters: `enabled`, `trigger`,
  `builtin`, `q`, `page`, `per_page`.
- `GET /api/v2.1/workflows/statistics` — catalog KPIs.
- `GET /api/v2.1/workflows/{id}` — one definition (accepts id, `key` or
  `builtin_key`).
- `POST /api/v2.1/workflows` — create custom definition (validated
  server-side: step ids unique, no `command`/`shell`/`exec`-style config
  keys, nuclei gate, retry ≤ 5, `depends_on` closure).
- `PATCH /api/v2.1/workflows/{id}` — update (built-ins refused, `409`).
- `DELETE /api/v2.1/workflows/{id}` — delete (built-ins refused, `409`).
- `POST …/{id}/duplicate` — copy; starts **disabled** pending review.
- `POST …/{id}/enable|disable` — toggle execution eligibility.
- `POST …/{id}/validate` — server-side validation report
  `{ valid, problems[] }`.
- `POST …/{id}/preview` — resolve the exact target list
  (`target_selection.policy`: `program_in_scope` | `asset_ids` |
  `custom_targets`) without executing; capped and truncated in the
  response.
- `POST …/{id}/execute` — body `{ program_id, owner? }`. Kill-switch
  check → dedup (active run for the same workflow + program returns
  `{ deduplicated: true }`) → per-program hourly quota (default 10) →
  enqueues a `QUEUED` run. Runs execute on the engine's next pass.

### Runs

- `GET /api/v2.1/workflow-runs` — filters: `status`, `trigger`,
  `program`, `workflow`, `since_hours`, `page`, `per_page`.
- `GET /api/v2.1/workflow-runs/{id}` — full execution state
  (progress, targets, warnings, errors, recovery count).
- `POST …/{id}/cancel` — honored at the next step boundary; tracked
  tool PIDs get SIGTERM.
- `POST …/{id}/pause` / `POST …/{id}/resume` — re-queues the run;
  completed steps are never re-executed. Resume fails while the kill
  switch is engaged.
- `GET …/{id}/steps` — per-step status, timings, retries, errors.
- `GET …/{id}/artifacts` — artifacts of the run (`artifact_type` filter).

### Schedules

- `GET /api/v2.1/workflow-schedules` — filters: `enabled`, `program`.
- `POST /api/v2.1/workflow-schedules` — body `{ workflow_id, program_id,
  schedule_type: hourly|daily|weekly|cron, timezone, hour?, minute?,
  day_of_week?, cron?, enabled? }`. Next fire time computed server-side
  (IANA timezone); impossible schedules are rejected with `422`.
- `PATCH /api/v2.1/workflow-schedules/{id}` — updates and recomputes
  the next run when enabled.
- `DELETE /api/v2.1/workflow-schedules/{id}`.
- Claiming is atomic in the Python scheduler — never double-enqueued.

### Policy, tools, audit, kill switch

- `GET /api/v2.1/recon/policy` — effective policy (stored over
  conservative defaults), approved nuclei templates, warnings.
- `PATCH /api/v2.1/recon/policy` — update editable keys (numeric limits,
  lists, ports, `nuclei_enabled`). Disabling is always allowed; enabling
  nuclei is an audited action and still restricted to allowlisted
  templates. Unknown keys are dropped; values are validated/coerced.
- `GET /api/v2.1/recon/tools` — per-tool installed/version status with
  last-health timestamp (reported from engine snapshots, never faked).
- `GET /api/v2.1/recon/tools/health` — aggregate counts.
- `GET /api/v2.1/recon/audit-logs` — filters: `action`, `decision`,
  `actor`, `program`, `run_id`, `since_hours`, `q` (regex-escaped
  target search).
- `GET /api/v2.1/recon/artifacts` — filters: `artifact_type`, `program`,
  `run_id`, `asset_id`, `since_hours`.
- `GET /api/v2.1/recon/kill-switch` — current state.
- `POST /api/v2.1/recon/kill-switch` — body `{ reason? }`; engages the
  global stop (cancels queued/running runs; engine signals PIDs).
- `DELETE /api/v2.1/recon/kill-switch` — disengages (audited).

---

## Errors

| Status | Meaning |
|---|---|
| `404` | Unknown id (invalid ObjectId or missing document) |
| `409` | Duplicate local program |
| `422` | Validation failed — `{ "message": ..., "errors": { field: [..] } }` |
| `429` | Rate limit exceeded |
| `503` | MongoDB unavailable (health endpoint) |

## Program intelligence and strategy (Module 06)

All paths below are relative to `/api/v2.1`. The collector builds profiles,
coverage snapshots, scores and recommendations from stored observations; the
API serves these records. Scores rank research priority, not vulnerability or
payout probability, and do not confer authorization.

- `GET /program-intelligence/overview`, `/program-intelligence/programs`, and
  `/program-intelligence/programs/{id}` provide the overview and profiles.
  Per-program `coverage`, `scope-analysis`, `scope-history`, `priority`, and
  `priority-history` endpoints expose stored evidence. Coverage uses
  `covered_entries` and `coverage_pct` (a fraction from 0 to 1, or null).
- `POST /program-intelligence/programs/{id}/sync` queues a request. The next
  enabled collector cycle claims it and records `SUCCESS` or `FAILED` in
  `scope_collection_jobs`. Requests do not trigger target traffic. A collector
  interrupted during a request can leave it `RUNNING` and needs operational
  inspection. The regular collector cycle also refreshes all profiles.
- `/recommendations` supports listing, details and review actions;
  `/research-plans` supports creation and lifecycle changes. Plan readiness
  checks scope authorization; neither a recommendation nor a plan launches work.
- `/advisories` exposes stored public advisory records. Advisory matches are
  leads for manual verification, not assertions of exploitability. The refresh
  endpoint does not itself fetch feeds.
- `POST /comparisons` compares 2–6 distinct programs; `POST /comparisons/store`
  saves the same factual snapshot. `GET /comparisons` and
  `DELETE /comparisons/{id}` manage saved snapshots.
- `GET` and `PATCH /priority-settings` read and update factor weights. Each
  weight must be 0–100 and their total must be at least 20. Changes apply to
  future scoring; previous weights are retained with the current settings.

The Vue dashboard starts at `/strategy`. For development without Laravel,
`npm run mock-api` in `Watch-Tower-Vue-Js-Core` provides fake data; its Module 06
mutations are in-memory only and are lost when the demo server restarts. It is
not a substitute for API, MongoDB, authorization, or integration testing.


---

## Authentication & access grants

Every `/api/v2.1/**` route except `POST /auth/login` sits behind
`auth:sanctum` + the `token.ability:api` middleware:

- missing/invalid token → `401 {"message":"Unauthenticated."}`
- token without the `api` ability → `403 {"message":"Wrong token ability."}`

### `POST /api/v2.1/auth/login` — 10 req/min

```json
{ "email": "researcher@example.com", "password": "…" }
```

```json
{
  "data": {
    "token": "1|…",
    "token_type": "Bearer",
    "user": {
      "id": "6926…",
      "name": "R",
      "email": "researcher@example.com",
      "system_role": null,
      "programs": { "6850…": "researcher" }
    }
  }
}
```

`401` for unknown e-mail or wrong password (a dummy hash keeps the timing of
both identical). The Sanctum token carries the `api` ability and works on all
protected routes until logout or expiry. There is no self-registration.

### `POST /api/v2.1/auth/logout` · `GET /api/v2.1/auth/me`

Logout revokes **only the presented token**. `me` returns the identity as the
server sees it — `system_role` is `"operator"` for administrators (else
`null`) and `programs` maps every live grant to its role:

```json
{ "data": { "id": "…", "name": "…", "email": "…",
            "system_role": "operator",
            "programs": { "6850…": "researcher" } } }
```

### Access grants (operator only)

Roles and the abilities they unlock (`App\Security\ProgramAccess`):

| Role | Abilities |
|---|---|
| `viewer` | `read` |
| `researcher` | `read`, `review`, `evidence` |
| `admin` | `read`, `review`, `evidence`, `admin` |

- `GET /api/v2.1/admin/access-grants` — filters `program`, `user`, `role`,
  `include_revoked` (default excludes revoked), `per_page` (≤100). Items:
  `{id, user_id, user_email, program_id, role, revoked_at, created_at}`.
- `POST /api/v2.1/admin/access-grants` — `{user_id | email, program_id,
  role}` → `201`. Grants may only reference existing programs (`404`);
  re-granting a revoked pair revives it (`revoked_at: null`).
- `DELETE /api/v2.1/admin/access-grants/{id}` → soft revoke
  (`{data: {id, revoked_at}}`); audits keep revoked grants visible.

All three require `system_role: operator` — anyone else gets
`403 {"message":"Only administrators manage access."}`. The console
equivalent:

```bash
php artisan watchtower:grant researcher@example.com <program-id> researcher
```

**Gate semantics on findings routes** (deny by default, per program):

- no `read` grant → `404` on detail routes (existence hidden), `403` on the
  list;
- `read` present but the required ability missing (viewer writing evidence,
  viewer reading evidence, viewer noting) → `403`;
- operators get **no implicit bypass** — every check is grant-based.

---

## Findings (Module 07)

All findings routes require a bearer token with the `api` ability **and** the
per-program grant above. Responses use `{ "data": … }` unless noted; errors
follow [Errors](#errors).

### Listing & manual ingest

- `GET /api/v2.1/findings` — filters: `program`, `status`, `severity`,
  `category`, `validation_status`, `assigned_to`, `q` (case-insensitive
  regex on title/endpoint), `page`, `per_page` (≤100, default 25). Sort:
  `last_observed_at` desc. `program` the caller cannot read → `404`.
- `POST /api/v2.1/findings` — manual ingest (needs `review`):
  `{program_id, endpoint, title, category?, asset_id?, rule_id?, parameter?,
  security_boundary?, raw_severity?, source_id?}`. The endpoint is
  re-checked against the program's **latest scope snapshot** — not
  `IN_SCOPE` (or no snapshot/inactive program) → `422`; non-HTTP schemes →
  `422`. Query strings are stripped before storage. The same `source_id` is
  idempotent (`200` + original). New finding → `201`.

### Detail, edit, lifecycle

- `GET /api/v2.1/findings/{id}` → finding + `evidence_count` (non-archived)
  + `relationships` + `latest_report_version`.
- `PATCH /api/v2.1/findings/{id}` (`review`) — partial edit of `title`,
  `category`, `severity`, `severity_rationale`, `cwe`. A non-null `severity`
  requires a non-empty `severity_rationale` (`422`). Program, endpoint,
  fingerprint and ownership are immutable.
- `POST /api/v2.1/findings/{id}/transition` (`review`) —
  `{to_status, reason, evidence_ids?}` → `200 {data, event}`. `reason`
  3–500 chars; `evidence_ids` must belong to the finding. Illegal edge →
  `422` with the table below; race on status → `409`.

  | From | Allowed next |
  |---|---|
  | NEW | NEEDS_TRIAGE, ARCHIVED |
  | NEEDS_TRIAGE | UNDER_REVIEW, FALSE_POSITIVE, DUPLICATE, ARCHIVED |
  | UNDER_REVIEW | AWAITING_EVIDENCE, REQUIRES_MANUAL_VALIDATION, VALIDATED, FALSE_POSITIVE, DUPLICATE, INFORMATIVE |
  | AWAITING_EVIDENCE | UNDER_REVIEW, ARCHIVED |
  | REQUIRES_MANUAL_VALIDATION | UNDER_REVIEW, VALIDATED, FALSE_POSITIVE |
  | VALIDATED | REPORT_READY, UNDER_REVIEW, FALSE_POSITIVE |
  | REPORT_READY | SUBMITTED, UNDER_REVIEW |
  | SUBMITTED | ACCEPTED, DUPLICATE, INFORMATIVE, REJECTED |
  | ACCEPTED | RESOLVED |
  | RESOLVED | REOPENED, ARCHIVED |
  | REOPENED | UNDER_REVIEW, RESOLVED |
  | DUPLICATE / INFORMATIVE / REJECTED / FALSE_POSITIVE | UNDER_REVIEW, ARCHIVED |
  | ARCHIVED | REOPENED |

  Extra gates (fail closed, `422`): `VALIDATED` needs ≥1 non-archived
  evidence; `REPORT_READY` needs the latest report draft with
  `title, summary, description, reproduction_steps, expected_behavior,
  actual_behavior, impact` all non-empty **and**
  `reproduction_verified: true`, plus a fresh `IN_SCOPE` re-check of the
  endpoint (the 422 body lists what is missing). `SUBMITTED`/`ACCEPTED` are
  explicit human records — reason only.

- `GET /api/v2.1/findings/{id}/history` → `{data: [events]}` (embedded,
  append-only): `{from, to, actor, actor_name, reason, evidence_ids,
  created_at}`.

### Validation (review)

- `POST /api/v2.1/findings/{id}/validate` —
  `{validation_status, method, explanation, confidence?, evidence_ids?}` →
  `201 {data, record}`. Statuses: `UNREVIEWED`, `EVIDENCE_RECEIVED`,
  `PRELIMINARY_VALIDATION`, `REQUIRES_MANUAL_VALIDATION`, `STRONG_EVIDENCE`,
  `CONFIRMED_BY_RESEARCHER`, `FALSE_POSITIVE`, `INCONCLUSIVE`. The first four
  (minus UNREVIEWED) require ≥1 non-archived evidence (`422` otherwise);
  `CONFIRMED_BY_RESEARCHER` is only ever recorded through this explicit
  call. Records are append-only and mirror onto the finding's
  `validation_status`.
- `GET /api/v2.1/findings/{id}/validation-history` — paginated records
  `{validation_status, method, confidence, explanation, evidence_ids,
  actor, created_at}`.

### Evidence (`evidence` ability — viewers get 403 even on read)

- `POST /api/v2.1/findings/{id}/evidence` —
  `{type, content, summary?, sensitivity?, expires_at?}` → `201`.
  `content` is a structured object validated per `type`:

  | type | content shape |
  |---|---|
  | `status_code` | `{status_code: 100–599 int}` |
  | `header_names` | `{header_names: [name,…]}` — names only (`^[A-Za-z0-9-]{1,100}$`), values rejected `422` |
  | `dns` | `{records: [{type,name,value},…]}` ≤50 |
  | `fingerprint` | `{server?, technology?, framework?, language?, headers?}` |
  | `scanner_output` | `{tool: "…", template_id?, matched_at?, matcher_name?}` — raw payloads rejected |
  | `researcher_note` / `steps` | `{text}` ≤4000 chars |
  | `screenshot_ref` | `{filename, sha256?}` — server-side plain name, hex digest |
  | `event` | `{name}` |

  Secrets are redacted before persistence (`redaction_status: APPLIED`,
  `redaction_count`); `sha256` is the digest of the canonical JSON.
- `GET /api/v2.1/findings/{id}/evidence` — paginated, non-archived only.
- `DELETE /api/v2.1/findings/{id}/evidence/{evidenceId}` — soft archive →
  `{data: {id, archived_at}}`; already-archived is idempotent.

### Notes, assignment, recommendations (`review`)

- `POST /api/v2.1/findings/{id}/notes` `{note}` (1–2000 chars) → `201`;
  `GET` paginated.
- `POST /api/v2.1/findings/{id}/assign` `{assignee_id}` → `200` (detail).
  The assignee must exist (`404`) and hold a **live** grant on this program
  (`422` otherwise).
- `GET /api/v2.1/findings/{id}/recommendations` — related open suggestions
  with reasons; never auto-converted.
- `POST /api/v2.1/findings/{id}/recommendations/{recommendationId}/dismiss`
  `{reason}` → `200 {data:{id, status:"DISMISSED"}}`; already dismissed →
  `409`.

### Duplicates & relationships

- `GET /api/v2.1/findings/{id}/duplicates` (`read`) — candidate list
  (same endpoint/title) with `{id, title, endpoint, status, severity,
  similarity}`.
- `POST /api/v2.1/findings/{id}/merge` (`review`) — called **on the
  duplicate**: `{target_id: canonicalId, reason}` → `201 {data:
  relationship, finding}`. Moves observations/evidence to the canonical
  finding, sets `status: DUPLICATE` + `merged_into`. Guards: self-merge →
  `422`, already-merged/`DUPLICATE` → `422`, canonical itself a duplicate →
  `422`, active pair → `409`, >5000 linked docs → `422`, concurrent status
  change → `409` with full compensation (moves reverted, relationship
  `ABORTED`).
- `POST /api/v2.1/findings/{id}/separate` (`review`) — `{relationship_id,
  reason}` → `200 {data, finding}`; only the duplicate (left) side may call
  it. Restores exactly the ids the merge moved **if they still sit on the
  canonical finding**, clears `merged_into`, returns the pre-merge status
  (fallback `UNDER_REVIEW`), relationship → `SEPARATED`.
- `POST /api/v2.1/findings/{id}/mark-related` (`review`) — `{target_id,
  reason}` → `201 {data: relationship}` (`kind: RELATED`).

### Reports (versioned drafts; `review` writes, `read` lists)

- `POST /api/v2.1/findings/{id}/reports` — `{fields, evidence_ids?,
  reproduction_verified?}` → `201`. One draft only: a second create → `409`.
  `fields` keys must be one of `title, summary, affected_asset,
  classification, description, preconditions, reproduction_steps,
  expected_behavior, actual_behavior, impact, evidence, remediation,
  references`; each ≤10 000 bytes; unknown key → `422`.
- `GET /api/v2.1/findings/{id}/reports` — version history, newest first.
- `GET /api/v2.1/reports/{reportId}` — one version.
- `PATCH /api/v2.1/reports/{reportId}` — `{version, fields?, evidence_ids?,
  reproduction_verified?}`. `version` is the optimistic lock: mismatch →
  `409 {message, current_version}`. Success → `201` with the **new** version
  (`current + 1`); versions are immutable documents.
- `GET /api/v2.1/reports/{reportId}/export?format=markdown|html|json`
  (`review`) — attachment download (`Content-Disposition`, `nosniff`,
  `no-store`); empty sections render `[Not provided — unverified]`,
  unverified claims `[Not researcher-verified]`; other formats → `422`.

### Notifications

Manually created findings enqueue a document in the shared
`finding_notifications` outbox (same shape as the Python collector's
findings digest: id, cleaned title, status, severity, confidence — never
evidence or request data). The collector's `deliver_notifications` flush
sends one grouped digest per cooldown window over the configured channels
(`FINDING_NOTIFY_*`, see `Watch-Tower-Python-Core/.env.example`).

### Vue workspace

The dashboard implements this contract at `/login`, `/findings`,
`/findings/{id}` (session required; server re-checks everything) and
`/grants` (operator). A 401 clears the stored token and returns protected
pages to `/login`; login failures stay on the form.
