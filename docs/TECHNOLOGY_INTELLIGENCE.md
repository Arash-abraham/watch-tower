# Module 03 — Technology & Fingerprint Intelligence

Watch Tower detects which technologies run on inventoried assets, tracks how that
picture changes over time, and flags observations that deserve a manual look.
Detection is passive-first; active fingerprinting is strictly scope-gated and
SSRF-hardened. Nothing in this module exploits, scans for, or confirms
vulnerabilities — exposure labels are **review signals only**.

## Design principles

- **Scope is the law.** Active fingerprinting only ever touches assets that the
  Module 02 scope evaluator confirms as `IN_SCOPE` at execution time (not at
  queue time). Arbitrary URLs are never accepted; only inventoried assets are
  contacted. Out-of-scope redirects terminate the fetch.
- **Evidence or nothing.** Every detection stores the exact signals that
  produced it (provider, signal, matched value). Versions are only recorded
  when evidence states them; nothing is inferred or guessed.
- **Conservative claims.** Category conflicts between signatures are preserved
  and surfaced, never silently resolved. Absence of a signal is not treated as
  proof of removal — removal requires `TECH_REMOVAL_MISS_THRESHOLD`
  consecutive misses, and the event wording says so.
- **Advisories are references, not findings.** Advisory matching only fires on
  `EXACT` versions inside an affected range (`ADVISORY_MATCH`); `FAMILY`
  precision at best yields `NEEDS_MANUAL_REVIEW`. Every exposure payload
  carries a disclaimer that these are NOT confirmed vulnerabilities.
- **Fault isolation.** A failing provider emits `TECHNOLOGY_PROVIDER_FAILED`
  (observation noise, not a technology change) and never corrupts the stored
  inventory.

## Taxonomy

12 categories: `WEB_SERVER`, `CDN_PROXY`, `CMS`, `FRAMEWORK`,
`JAVASCRIPT_LIBRARY`, `ANALYTICS`, `HOSTING_PAAS`, `SECURITY_WAF`,
`OPERATING_SYSTEM`, `DATABASE`*, `LANGUAGE_RUNTIME`*, `OTHER`
(*evidence-only — never claimed from indirect signals).

Version precision: `EXACT` / `FAMILY` / `RANGE` / `UNKNOWN`.
Observation status: `ACTIVE` → `STALE` → `REMOVED` (miss-count driven).
Exposure labels: `POSSIBLE_EXPOSURE`, `OUTDATED_TECHNOLOGY`, `END_OF_LIFE`,
`ADVISORY_MATCH`, `NEEDS_MANUAL_REVIEW`.

## Providers

| Provider | Mode | Signals |
|---|---|---|
| `http-headers` | active | `Server`, `X-Powered-By`, cookies, security headers |
| `html-content` | active | meta generators, HTML markers, paths |
| `script-assets` | active | script/link URLs, JS library fingerprints |
| `tls-metadata` | active | certificate issuer/SAN infrastructure hints |
| `dns-infrastructure` | passive | CNAME/NS/MX provider mapping |

Signatures live in `core/technology_intelligence/data/signatures.json`
(62 built-in, validated at load; `TECH_SIGNATURE_PATH` merges a custom pack).
Regexes are checked with a ReDoS heuristic and executed with bounded input.

## Active fetch hardening

`BoundedHttpClient` resolves and pins IP addresses before connecting, rejects
private/reserved ranges, literal IPs, credentials in URLs, non-HTTP(S) schemes
and unusual ports; verifies the peer on every hop (DNS-rebinding defense);
re-authorizes every redirect destination against scope; caps time
(`TECH_FETCH_TIMEOUT`), size (`TECH_FETCH_MAX_BYTES`) and redirects
(`TECH_FETCH_MAX_REDIRECTS`).

## Events

`TECHNOLOGY_FIRST_SEEN`, `TECHNOLOGY_REDISCOVERED`,
`TECHNOLOGY_REMOVED_FROM_OBSERVATION`, `TECHNOLOGY_VERSION_CHANGED`,
`TECHNOLOGY_CONFIDENCE_CHANGED`, `TECHNOLOGY_CATEGORY_CHANGED`,
`TECHNOLOGY_CONFLICT_DETECTED`, `TECHNOLOGY_PROVIDER_FAILED` — appended to
`technology_events`, never mutated. Notifications are digested with a priority
floor, cooldown, per-program mute list and item cap
(`TECH_NOTIFY_*` settings), mirroring Modules 01/02.

## Collections

`technology_catalog`, `technology_signatures`, `technology_observations`,
`technology_versions`, `technology_events`, `technology_advisories`,
`fingerprint_jobs`, `technology_provider_status`. Migration
`2026_12_03_000003` creates indexes only; `down()` never drops data.

## Jobs

`fingerprint_jobs` queue: `QUEUED → RUNNING → SUCCESS | FAILED | CANCELLED`,
priority 0–100, retries up to `TECH_JOB_MAX_ATTEMPTS` with backoff;
a scope denial cancels the job instead of retrying. `PROGRAM` jobs expand to
at most `TECH_PROGRAM_JOB_ASSET_LIMIT` IN_SCOPE assets. The monitor drains
`TECH_JOB_DRAIN_LIMIT` jobs per cycle with per-job fault isolation.

## CLI

```bash
python tech_intel.py status                                   # engine + provider health
python tech_intel.py fingerprint --asset <id> [--run]         # queue (and run) an asset job
python tech_intel.py fingerprint --program <id> [--priority N] [--force]
python tech_intel.py jobs [--drain] [--limit N]               # list or drain the queue
python tech_intel.py exposure [--recompute] [--limit N]       # list/recompute review labels
python tech_intel.py advisories [--refresh] [--technology X]  # reference advisories
python tech_intel.py signatures --validate                    # lint the signature pack
```

## API (prefix `/api/v2.1`, throttle 120/min)

- `GET technologies/catalog`, `GET technologies/{id}`,
  `GET technologies/categories`, `GET technologies/statistics`
- `GET technologies/observations` (filters: `category`, `status`, `label`,
  `technology`, `q`, `min_confidence`)
- `GET technologies/signatures`, `GET technologies/providers`,
  `GET technologies/{id}/advisories`
- `GET assets/{id}/technology-observations|-history|-events|-exposure`,
  `POST assets/{id}/fingerprint`
- `GET programs/{id}/technologies|technology-statistics`,
  `POST programs/{id}/fingerprint` (deduped: identical QUEUED/RUNNING job
  returns 200 with `meta.created=false`)
- `GET fingerprinting/jobs[/statistics|/{id}]`,
  `POST fingerprinting/jobs/{id}/cancel` (409 unless QUEUED/RUNNING)
- `GET technology-events[/statistics|/{id}]`, `GET technology-advisories`

The legacy `GET technologies` and `GET assets/{id}/technologies` endpoints are
unchanged.

## Frontend

`/technology` (overview), `/technology/inventory`, `/technology/changes`,
`/technology/exposure` (disclaimer banner; deep-linkable via `?label=`),
`/technology/jobs`, `/technology/catalog/:id`; the asset detail page gains a
Technology section with observation detail and a scope-gated Fingerprint
button.

## Configuration

See `Watch-Tower-Python-Core/.env.example` (`TECH_*` block) and
`docker-compose.yml`. Advisory sources default to `osv,ghsa`.

## Tests

- Python: `cd Watch-Tower-Python-Core && python3 -m pytest tests/ -q`
  (76 Module 03 tests; full suite 244).
- Laravel: `docker compose exec api php artisan test`
  (`TechnologyIntelligenceApiTest` self-skips without MongoDB).
- Vue: `cd Watch-Tower-Vue-Js-Core && npx vitest run && npm run build`.
