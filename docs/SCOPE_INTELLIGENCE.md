# Scope & Change Intelligence Engine (Module 02)

Continuous, versioned, auditable monitoring of bug bounty program
scope. Built on top of the existing collection pipeline
(`sources → normalizer → programs`) and the Asset Intelligence engine
(Module 01). Program scope is the authorization boundary for all
security research — this module treats it that way.

---

## Design principles

1. **Immutable snapshots.** Every meaningful scope state is stored as a
   versioned document in `scope_snapshots` and never updated in place.
   History is complete and reconstructible for any point in time.
2. **Deterministic hashing.** The normalized scope hash is built from
   sorted `rule_type|inclusion|normalized_value|restrictions` lines, so
   the same scope produces the same hash regardless of provider response
   ordering. Formatting-only changes (case, duplicates, re-ordering)
   never create a new version — the raw hash is still recorded for audit.
3. **Conservative evaluation.** `*.example.com` never matches the apex,
   an exact rule never matches subdomains, exclusions win by
   specificity, ambiguity yields `CONFLICT` and no match yields
   `UNKNOWN`. Nothing is ever promoted to `IN_SCOPE` by guessing.
4. **Failures are never destructive.** A failed or incomplete collection
   produces a `SCOPE_COLLECTION_FAILED` event and leaves the last
   snapshot current. It never looks like a scope removal, and assets are
   never deleted — only reclassified.
5. **Manual actions are audited.** Scope overrides and conflict
   resolutions require an actor and a reason and are appended to
   `scope_audit_logs`.

---

## Normalized rule model

Every raw scope entry is classified into one of 11 types:

| Type | Example | Matching semantics |
| --- | --- | --- |
| `EXACT_DOMAIN` | `api.example.com` | that hostname only, never subdomains |
| `WILDCARD_DOMAIN` | `*.example.com` | strict subdomains only, never the apex |
| `IP_ADDRESS` | `192.0.2.5` | exact canonical IP |
| `CIDR_RANGE` | `192.0.2.10/24` → `192.0.2.0/24` | network membership (canonicalized) |
| `URL` | `https://app.example.com/api` | host match; host + path prefix for URL assets |
| `URL_PATTERN` | `api-*.example.com` | kept, never evaluated permissively |
| `MOBILE_APPLICATION` | (hinted by source metadata) | identical string only |
| `ANDROID_PACKAGE` | `com.acme.app`, Play Store URLs | identical string only |
| `IOS_APPLICATION` | App Store / TestFlight URLs | identical string only |
| `SOURCE_CODE_REPOSITORY` | `https://github.com/acme/x` | identical string only |
| `OTHER` | free text | kept for audit, **never** matched |

Rules carry: `rule_id` (sha256 of `type|inclusion|normalized_value`),
raw `originals` (duplicates are merged, raw strings preserved),
`restrictions`/`eligibility` from provider metadata, and `valid`
(unparseable values are kept but flagged and excluded from matching).
Hostnames are IDNA-encoded, CIDRs canonicalized, URLs normalized
without over-normalizing (path case and structure preserved).
Exclusions come only from the program data — they are never invented.

## Scope states

`IN_SCOPE`, `OUT_OF_SCOPE`, `UNKNOWN`, `CONFLICT`, `PENDING_REVIEW` —
shared with Module 01. `UNKNOWN` and `CONFLICT` are honest answers and
are never silently upgraded.

---

## Pipeline

`monitor.py` runs the scope pipeline after every successful source sync
(disable with `--no-scope-intel`):

1. **Snapshot** (`snapshots.py`) — parse the stored program document,
   hash the normalized rules, create version N+1 only when the hash
   changed. The `scope_rules` explorer view is updated (removed rules
   become `active: false`, never deleted).
2. **Diff** (`differ.py`) — rule-level added/removed/modified **plus
   semantic pairing**: `api.example.com → *.api.example.com` is
   reported as `wildcard_broadened` (EXPANSION), the reverse as
   `wildcard_narrowed` (RESTRICTION); CIDR overlap produces
   `cidr_widened`/`cidr_narrowed`. Every change is classified
   EXPANSION / RESTRICTION / NEUTRAL from normalized semantics only.
3. **Events** (`events.py`) — 12 structured event types
   (`SCOPE_RULE_ADDED` … `ASSET_SCOPE_RECLASSIFIED`), each traceable to
   `old_version`/`new_version`/`snapshot_id` with confidence and an
   explainable priority. Initial snapshots create events but never
   notifications.
4. **Conflicts** (`evaluator.find_conflicting_rules`) — identical
   values on both sides become `scope_conflicts` documents +
   `SCOPE_CONFLICT_DETECTED` events (deduplicated while unresolved).
5. **Asset correlation** (`correlation.py`) — only assets matched by a
   *changed* rule are re-evaluated against the new snapshot (the
   evaluator is authoritative). Transitions update `asset_programs`
   and emit `ASSET_SCOPE_RECLASSIFIED`. Assets are never deleted.
6. **Impact** (`impact.py`) — per change: how many known assets became
   newly in scope / out of scope / unknown / conflicted, with samples.
   Programs above `SCOPE_ASYNC_IMPACT_THRESHOLD` assets are computed
   asynchronously (QUEUED → RUNNING → DONE/FAILED).
7. **Collection health** — per-source and per-program job records in
   `scope_collection_jobs`; failures raise `SCOPE_COLLECTION_FAILED`,
   the next success raises `SCOPE_COLLECTION_RECOVERED`. API refresh
   requests (`POST …/scope/refresh`) are drained on the next run.
8. **Notifications** (`notifications.py`) — one deduplicated digest per
   cooldown via the existing Telegram/Discord notifier, filtered by
   `SCOPE_NOTIFY_MIN_PRIORITY`. Delivered events are marked and never
   re-sent; failed deliveries stay pending.

## Priority scoring

Every event gets a 0–100 **attention-priority** score (explicitly not a
vulnerability probability) banded CRITICAL ≥80, HIGH ≥60, MEDIUM ≥40,
LOW ≥20, INFO. The contributing factors are stored on the event
(`priority_factors`) so every score is explainable. Weights are
configurable via `SCOPE_WEIGHT_<FACTOR>` environment variables
(`expansion`, `restriction`, `wildcard_rule`, `large_cidr`,
`exclusion_added`, `conflict`, `first_version`, …— see
`core/scope_intelligence/scoring.py`).

---

## Collections

| Collection | Content |
| --- | --- |
| `scope_snapshots` | immutable versions; unique `(program_id, version_number)` |
| `scope_rules` | current rule view per program; unique `(program_id, rule_id)` |
| `scope_change_events` | structured events with priority + factors |
| `scope_collection_jobs` | source runs, program snapshots, API refresh requests |
| `scope_conflicts` | contradictory rules awaiting audited resolution |
| `scope_impact_reports` | asset impact per version pair; unique `(program_id, new_version, old_version)` |
| `scope_audit_logs` | append-only manual action trail |

Indexes are created by the Python engine (`ensure_scope_indexes`) and
mirrored in the Laravel migration
`2026_12_03_000002_create_scope_intelligence_collections.php`.

---

## CLI

```bash
python scope_intel.py sync [-s SOURCE] [-p SLUG]   # snapshot/diff stored programs
python scope_intel.py versions -s hackerone -p acme
python scope_intel.py show -s hackerone -p acme [-v 3]
python scope_intel.py compare -s hackerone -p acme -a 1 -b 2
python scope_intel.py evaluate -s hackerone -p acme api.example.com --type SUBDOMAIN
python scope_intel.py events [--priority HIGH] [--limit 30]
python scope_intel.py conflicts
python scope_intel.py impact -s hackerone -p acme
python scope_intel.py jobs
python scope_intel.py override -s SRC -p SLUG TARGET --type SUBDOMAIN \
    --status OUT_OF_SCOPE --actor you --reason "program owner confirmed"
python scope_intel.py notify [--force]
```

Via Docker: `docker compose run --rm collector python scope_intel.py <cmd>`.

## API (prefix `/api/v2.1`, throttle 120/min)

| Endpoint | Description |
| --- | --- |
| `GET programs/{id}/scope` / `…/scope/current` | latest snapshot (`include_raw=1` adds raw scope) |
| `GET programs/{id}/scope/rules` | paginated rules of the program (filter/search) |
| `GET programs/{id}/scope/versions` | version history |
| `GET programs/{id}/scope/versions/{v}` | one immutable snapshot |
| `GET programs/{id}/scope/compare?from=&to=` | rule-level diff + related events |
| `GET programs/{id}/scope/impact` | impact reports for the program |
| `POST programs/{id}/scope/refresh` | queue an audited refresh request (idempotent) |
| `GET scope-changes` | events (filters: event_type, priority, impact, program, source, since, sort=priority) |
| `GET scope-changes/statistics` | totals, by type/priority/impact |
| `GET scope-changes/{id}` | one event incl. priority factors |
| `GET scope-changes/{id}/impact` | impact report of the event's version pair |
| `POST scope/evaluate` | `{program_id, asset, asset_type}` → conservative evaluation |
| `POST scope/evaluate/batch` | up to 500 assets at once |
| `GET scope-collection/jobs[/statistics]` | collection health |
| `GET scope-rules[/statistics]` | cross-program rules explorer |
| `GET scope-conflicts` | unresolved (default) or resolved conflicts |
| `POST scope-conflicts/{id}/resolve` | audited manual resolution (`resolution`, `actor`) |

The PHP evaluator (`App\Support\ScopeMatcher`) is a documented mirror
of the authoritative Python evaluator; semantics changes must land in
Python first.

## Frontend

`/scope` overview · `/scope/timeline` change feed · `/scope/diff`
version comparison · `/scope/changes/{id}` event detail (score factors
+ asset impact) · `/scope/rules` explorer · `/scope/conflicts` audited
conflict center · `/scope/collection` collection health ·
`/programs/{id}/scope` per-program scope with evaluate widget, version
history and refresh request.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `SCOPE_NOTIFY_MIN_PRIORITY` | `MEDIUM` | minimum priority included in digests |
| `SCOPE_NOTIFY_MAX_ITEMS` | `30` | max lines per digest |
| `SCOPE_NOTIFY_COOLDOWN_SECONDS` | `900` | spacing between digests |
| `SCOPE_ASYNC_IMPACT_THRESHOLD` | `2000` | assets above which impact is computed async |
| `SCOPE_WEIGHT_*` | see `scoring.py` | priority scoring weights |

## Security mandates (enforced + tested)

- Scope history is immutable; versions are only ever appended.
- A failed or partial collection never deletes or restricts scope data.
- `UNKNOWN`/`CONFLICT` are never auto-promoted to `IN_SCOPE`.
- Scope restrictions reclassify assets; they never delete them.
- Manual overrides and conflict resolutions require actor + reason and
  are appended to `scope_audit_logs`.

## Tests

- Python: `cd Watch-Tower-Python-Core && python3 -m pytest tests/ -q`
  (includes `tests/test_scope_intelligence.py`: normalization matrix,
  IDNA/CIDR canonicalization, order-independent hashing, snapshot
  immutability + dedupe, semantic diffs, conservative evaluation,
  scoring configurability, correlation, impact, failure handling,
  override auditing, notification dedupe/cooldown/failure retention).
- Laravel: `php artisan test` (via Docker) — validation everywhere,
  `ScopeMatcher` semantics mirror tests, data-backed tests when MongoDB
  is reachable.
- Vue: `npm test` (`tests/scope-intelligence.test.js`) and `npm run build`.
