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

Rate limit: 120 requests per minute per IP (`429` when exceeded).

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
