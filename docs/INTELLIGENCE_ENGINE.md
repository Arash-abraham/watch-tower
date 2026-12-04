# Module 04 — Smart Change Detection & Risk Prioritization Engine

Watch Tower's intelligence engine ingests every event produced by the
Asset (01), Scope (02) and Technology (03) modules plus legacy platform
changes, normalizes them into one canonical model, filters noise,
correlates related events into **intelligence incidents**, and scores
each incident with an explainable, versioned, reproducible priority.

A priority score ranks *investigation effort*. It is **not**
exploitability, never claims a vulnerability exists, and never grants
authorization.

## Design principles

- **Raw events are sacred.** The source collections (`asset_events`,
  `scope_change_events`, `technology_events`, `changes`) remain the
  immutable raw store. Canonical events keep provenance via
  `source_collection` + `source_id`; normalization never rewrites the
  originals, and resolving/dismissing an incident never deletes events.
- **Idempotent ingestion.** A source document is ingested at most once
  (provenance check); re-running an adapter is always safe. Malformed
  documents become auditable `DEAD_LETTER` records and never block the
  rest of the batch; a failing adapter never stops the other adapters.
- **Dedup merges, never discards.** The same logical change observed
  again inside the dedup window (default 24h) increments `occurrences`
  and records the extra source id. Outside the window it is a new,
  legitimate recurrence. Occurrences never inflate scores.
- **Noise is flagged, not deleted.** Provider failures, sub-threshold
  confidence drift, formatting-only diffs and premature removals are
  marked `noise` with a stored reason — reversible, auditable, and
  visible in the feed's "Filtered noise" view.
- **Explainable everything.** Correlation groups store why events were
  grouped; every score stores its factors, weights, fractions, model
  version and timestamp (append-only `intelligence_scores`).

## Canonical event model

`intelligence_events`: `event_type` (source-native, preserved),
`event_category`, `source_module`, `source_collection` + `source_id`
(provenance), `source_provider`, `program_id`, `asset_id`,
`occurred_at` (source time) vs `observed_at` vs `ingested_at`,
`previous_value`/`new_value`, `evidence`, `confidence` (0–1; Module 02
word confidences map HIGH=0.9/MEDIUM=0.6/LOW=0.3),
`scope_status_at_event`, `deduplication_key`, `occurrences`,
`merged_source_ids`, `noise`/`noise_reason`, `processing_status`
(`NORMALIZED`→`CORRELATED`, or `DEAD_LETTER`), `incident_id`,
`schema_version`.

Categories: `ASSET_DISCOVERY`, `SCOPE_CHANGE`, `INFRASTRUCTURE_CHANGE`,
`DNS_CHANGE`, `CERTIFICATE_CHANGE`, `TECHNOLOGY_CHANGE`,
`TECHNOLOGY_EXPOSURE`, `PROGRAM_CHANGE`, `PROVIDER_HEALTH`,
`ASSET_RELATIONSHIP_CHANGE`, `MULTI_SIGNAL_CHANGE`.

### Source adapters

| Adapter | Source collection | Notes |
|---|---|---|
| AssetEventsAdapter | `asset_events` | 13 Module 01 event types |
| ScopeEventsAdapter | `scope_change_events` | 12 Module 02 types; collection failures → PROVIDER_HEALTH |
| TechnologyEventsAdapter | `technology_events` | 8 Module 03 types; exposure-labelled details → TECHNOLOGY_EXPOSURE |
| PlatformChangesAdapter | `changes` | program lifecycle only — legacy `scope_added/removed` rows are skipped because Module 02 already emits semantic scope events (no double counting) |

## Semantic noise rules

- Provider/collection failures and recoveries are health telemetry,
  never asset/scope/technology changes.
- `TECHNOLOGY_CONFIDENCE_CHANGED` with drift < 0.15 is noise.
- Values identical after normalization (case, trailing dots, ordering)
  are formatting-only noise.
- Removal events below the source miss threshold are defensively
  flagged.

## Correlation

Groups are keyed by asset (`asset:<id>`), else program, else platform
slug. Assets linked in the Module 01 relationship graph fold into one
group. Events join an existing group only inside the correlation
window (default 48h) — otherwise a new group starts. Two events are
never merged merely because they are simultaneous. Groups spanning
more than one category become `MULTI_SIGNAL_CHANGE`.

## Incidents

Lifecycle: `OPEN → ACKNOWLEDGED → INVESTIGATING → RESOLVED/DISMISSED
→ REOPENED` with a validated transition map (identical in Python and
Laravel). New correlated evidence attaches to the active incident for
the same correlation key, resets `notified`, and automatically REOPENS
resolved/dismissed incidents (configurable). Every manual action —
transitions, assignment, notes, detaching a wrongly correlated event —
appends to `status_history` and `intelligence_audit_logs`. Detaching
an event re-scores the incident and leaves the event intact.

## Priority scoring (`intel-scoring-1.0`)

| Factor | Default weight |
|---|---:|
| scope_expansion | 20 |
| new_asset_significance | 15 |
| technology_change | 15 |
| advisory_relevance | 15 |
| infrastructure_change | 10 |
| affected_assets | 10 |
| observation_confidence | 10 |
| program_context | 5 |

`contribution = weight × fraction(0..1)`, score = Σ capped at 100;
bands: ≥80 CRITICAL, ≥60 HIGH, ≥40 MEDIUM, ≥20 LOW, else INFO (same as
Modules 02/03). Enforced principles: duplicates never inflate (unique
events only), missing evidence contributes zero, UNKNOWN/CONFLICT
scope stays cautious (0.4) and OUT_OF_SCOPE nearly nothing (0.1),
every calculation is stored append-only with factors + weights + model
version and is reproducible. Weights are configurable via
`INTEL_WEIGHT_*` variables.

## Recommendations

Deterministic, per-category safe review steps. The most restrictive
observed scope status wins the authorization note: OUT_OF_SCOPE /
UNKNOWN / CONFLICT ⇒ *passive review only*. No recommendation ever
contains exploitation guidance or promises a finding.

## Feedback & personal tuning

Feedback types: USEFUL, NOT_USEFUL, DUPLICATE, INCORRECT_CORRELATION,
INCORRECT_PRIORITY, FALSE_POSITIVE, NEEDS_INVESTIGATION. Three
negative votes on one (category, program) pair create a **per-user,
reversible mute hint** in `intelligence_preferences` that records its
cause. Feedback never changes global scoring — adaptive behavior is
explicit, versioned and deletable.

## Summaries & notifications

Deterministic digests (no model provider required) reference their
incident ids. Channel delivery reuses the existing notifier
(Telegram/Discord) with a priority floor, cooldown and item cap;
incidents notify once and again only when new evidence arrives.
An optional AI layer is intentionally **not** enabled: the repository
has no model-provider integration, and deterministic summaries cover
the requirement.

## Collections

`intelligence_events`, `intelligence_incidents`, `intelligence_scores`
(append-only), `intelligence_feedback`, `intelligence_preferences`,
`intelligence_audit_logs`, `intelligence_state` (adapter cursors +
digest state). Migration `2026_12_03_000004` creates indexes only;
`down()` never drops data.

## CLI

```bash
python smart_intel.py status                  # engine statistics
python smart_intel.py run                     # one ingest+correlate+score cycle
python smart_intel.py events [--noise|--dead-letters] [--category X]
python smart_intel.py incidents [--status open] [--priority high]
python smart_intel.py show <incident-id>      # full score explanation
python smart_intel.py digest [--hours 24] [--send]
```

The engine also runs automatically at the end of every `monitor.py`
cycle (skip with `--no-smart-intel`), fault-isolated from collection
and the other modules.

## API (prefix `/api/v2.1`, throttle 120/min)

- `GET intelligence/overview`, `GET intelligence/statistics`
- `GET intelligence/events[/statistics|/{id}]` — filters:
  `event_category`, `event_type`, `source_module`, `program`, `asset`,
  `noise`, `dead_letters`, `since_hours`, `q`
- `GET/POST intelligence/incidents`, `GET/PATCH
  intelligence/incidents/{id}`, `POST …/acknowledge|resolve|dismiss|assign`
  (invalid transition ⇒ 409), `GET …/history|related-events|recommendations`,
  `POST …/feedback`
- `GET intelligence/correlations` — grouping evidence explorer
- `GET intelligence/scoring-model`, `GET intelligence/scoring-rules`
- `GET/PATCH intelligence/preferences`

## Frontend

`/intel` overview (KPIs, priority/category distribution, pipeline
health, top incidents), `/intel/feed` (signal/noise/dead-letter views,
occurrence counters), `/intel/incidents` (filter + quick actions),
`/intel/incidents/:id` (score breakdown with factor bars, correlation
evidence, related events, recommendations, feedback, timeline/audit),
`/intel/settings` (scoring model transparency, personal preferences,
reversible mutes).

## Configuration

See `Watch-Tower-Python-Core/.env.example` (`INTEL_*` block) and
`docker-compose.yml`.

## Tests

- Python: `cd Watch-Tower-Python-Core && python3 -m pytest tests/ -q`
  (57 Module 04 tests; full suite 301).
- Laravel: `docker compose exec api php artisan test`
  (`SmartIntelligenceApiTest` self-skips without MongoDB).
- Vue: `cd Watch-Tower-Vue-Js-Core && npx vitest run && npm run build`.
