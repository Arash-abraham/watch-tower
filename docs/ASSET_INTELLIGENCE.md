# Module 01 — Advanced Asset Intelligence Engine

Unified, historical inventory of every asset observed for authorized Bug
Bounty programs: domains, subdomains, IPv4/IPv6 addresses, ASNs, DNS
records, TLS certificates, technologies, cloud attributions and the
providers that discovered them.

The module is an integrated extension of Watch Tower, not a separate
application:

- **Python Core** (`Watch-Tower-Python-Core/core/asset_intelligence/`)
  discovers, normalizes, classifies and writes everything to MongoDB.
- **Laravel Core** exposes the inventory as read-only `/api/v2.1`
  endpoints and manages discovery job queuing/cancellation.
- **Vue Core** renders the dashboard pages under `/assets`.

---

## Architecture

```
                         ┌──────────────────────────────────────────┐
                         │  Python Core (collector container)       │
 passive sources ──────► │  providers/  ── Observations ──► engine  │
 crt.sh, subfinder,      │                                   │      │
 amass, findomain,       │  normalizer → identity → scope    │      │
 commoncrawl, RDAP,      │  classifier → relationships       ▼      │
 keyed indexes           │  history/events          MongoDB writes  │
                         └──────────────┬───────────────────────────┘
                                        │ assets, asset_programs,
                                        │ asset_observations, asset_relationships,
                                        │ dns_records, certificates, technologies,
                                        │ discovery_jobs, discovery_sources, asset_events
                                        ▼
                         ┌──────────────────────────┐   ┌─────────────────────┐
                         │ Laravel API /api/v2.1    │──►│ Vue dashboard /assets│
                         └──────────────────────────┘   └─────────────────────┘
                                        │
                                        ▼
                         Telegram / Discord digests (core/notifier.py)
```

### Data flow

1. A discovery job (CLI or API-queued) runs one or more **providers**
   against an explicit wildcard in-scope root of a program.
2. Every provider returns normalized `Observation` objects; raw values
   never reach the database.
3. The **engine** upserts each observation: one document per
   `(asset_type, canonical_value)`, `first_seen` preserved, `last_seen`
   advanced, observation appended, provider recorded.
4. The **scope resolver** classifies the asset against the program's
   current rules and stores evidence; classification changes emit
   `SCOPE_CLASSIFICATION_CHANGED` events.
5. **Relationships** (HAS_SUBDOMAIN, RESOLVES_TO, USES_CERTIFICATE, …)
   are upserted idempotently with evidence and confidence.
6. **Events** accumulate in `asset_events`; `asset_intel.py notify`
   sends a deduplicated, grouped, cooldown-limited digest through the
   existing Telegram/Discord notifier.

---

## Security model

- **Passive by default.** Subfinder, Amass (`enum -passive`), Findomain,
  crt.sh, Common Crawl, the keyed indexes and RDAP never contact the
  target. The only active provider (DNS resolution) requires
  `allow_active=True` *and* an `IN_SCOPE` classification
  (`core/asset_intelligence/security.py`) and is not schedulable
  through the public API.
- **Relationships are intelligence, not authorization.** Assets found
  via DNS, ASN, shared hosting, reverse DNS or certificate SANs stay
  `UNKNOWN` unless a program scope rule matches them directly.
- **Scope semantics.** `IN_SCOPE` only on a direct rule match. When
  in-scope and out-of-scope rules both match, the more specific rule
  wins (an explicit `blocked.example.com` exclusion overrides
  `*.example.com`); equal specificity is `CONFLICT`. `UNKNOWN` and
  `CONFLICT` assets never enter active workflows.
- **SSRF guards.** Provider HTTP calls are restricted to an allowlist
  of known provider hosts, must use HTTPS, may not carry credentials
  and may never hit private/reserved addresses.
- **Job targets.** Discovery jobs only accept targets that are explicit
  wildcard in-scope roots of the selected program — both in the CLI and
  in the API.
- **History is append-only.** Missing assets transition
  `ACTIVE → INACTIVE` after `ASSET_INACTIVE_AFTER_MISSES` cycles; no
  document is ever deleted.
- **No secrets** in API responses, frontend code or example files.

---

## Database schema (MongoDB)

| Collection            | Identity / unique index                            | Contents |
|-----------------------|----------------------------------------------------|----------|
| `assets`              | `(asset_type, canonical_value)` unique             | unified inventory: type, canonical/display value, status, scope_status, confidence, providers, program_ids, first/last_seen |
| `asset_programs`      | `(asset_id, program_id)` unique                    | per-program scope status + evidence |
| `asset_observations`  | — (append-only)                                    | provider, observed value, metadata, observed_at |
| `asset_relationships` | `(source, target, relationship_type)` unique       | graph edges with evidence, provider, confidence, first/last_seen |
| `dns_records`         | — (append-only snapshots)                          | hostname, record_type, value, ttl, provider, observed_at |
| `certificates`        | `fingerprint` unique                               | CN, SANs, issuer, serial, validity window, linked asset ids |
| `technologies`        | `(asset_id, name, version)` unique                 | category, detection method, evidence, confidence |
| `discovery_jobs`      | `idempotency_key` unique                           | program, target, providers, status, progress, errors |
| `discovery_sources`   | `provider` unique                                  | success/failure counters, last error |
| `asset_events`        | — (append-only)                                    | event stream (13 event types) with previous/new values |
| `asset_statistics`    | `_id`                                              | notification cursor / cached aggregates |

Asset types: `DOMAIN`, `SUBDOMAIN`, `IP`, `ASN`, `CERTIFICATE`,
`SERVICE`, `TECHNOLOGY`, `CLOUD_PROVIDER`, `URL`, `DISCOVERY_SOURCE`.

Scope statuses: `IN_SCOPE`, `OUT_OF_SCOPE`, `UNKNOWN`,
`PENDING_REVIEW`, `CONFLICT`.

Indexes are created both by the Python engine
(`core/asset_intelligence/store.py`, idempotent, at startup) and by the
Laravel migration
(`2026_12_03_000001_create_asset_intelligence_collections.php`).

---

## Discovery providers

| Provider             | Kind                | Needs                                   |
|----------------------|---------------------|-----------------------------------------|
| `subfinder`          | local binary        | `subfinder` on PATH (collector image builds it) |
| `amass`              | local binary        | `amass` on PATH (passive mode only)      |
| `findomain`          | local binary        | `findomain` on PATH                      |
| `crtsh`              | HTTP (public)       | — (CT subdomain names)                   |
| `crtsh-certificates` | HTTP (public)       | — (full certificate records)             |
| `commoncrawl`        | HTTP (public)       | —                                        |
| `securitytrails`     | HTTP (keyed)        | `DISCOVERY_SECURITYTRAILS_KEY`           |
| `dnsdb`              | HTTP (keyed)        | `DISCOVERY_DNSDB_KEY`                    |
| `urlscan`            | HTTP (keyed)        | `DISCOVERY_URLSCAN_KEY`                  |
| `chaos`              | HTTP (keyed)        | `DISCOVERY_CHAOS_KEY`                    |
| `certspotter`        | HTTP (keyed)        | `DISCOVERY_CERTSPOTTER_KEY`              |
| `virustotal`         | HTTP (keyed)        | `DISCOVERY_VIRUSTOTAL_KEY`               |
| `rdap`               | HTTP (public)       | — (IP → ASN/org/country, passive)        |
| `dns`                | **active** resolver | `allow_active=True` + `IN_SCOPE` (never via API) |
| `technology`         | classifier          | passive signals supplied by the caller   |

Every provider implements the common interface (`discover`,
`validate_configuration`, `normalize_result`, `get_provider_name`,
`get_provider_status`) and inherits retries with backoff, rate
limiting and timeouts from `providers/base.py`. Missing binaries or
keys degrade to an `unavailable` status instead of failing jobs.

Check availability at any time:

```bash
cd Watch-Tower-Python-Core
python asset_intel.py providers
```

---

## Python CLI

```bash
cd Watch-Tower-Python-Core

# provider health
python asset_intel.py providers

# inventory a program's declared scopes (creates assets + classifications)
python asset_intel.py ingest-scopes -s hackerone -p example

# passive discovery for every wildcard in-scope root (idempotent jobs)
python asset_intel.py discover -s hackerone -p example
python asset_intel.py discover -s hackerone -p example --provider crtsh --provider crtsh-certificates
python asset_intel.py discover -s hackerone -p example --target example.com

# certificate expiry events + stale-asset transitions
python asset_intel.py monitor

# send the pending event digest (Telegram/Discord)
python asset_intel.py notify
python asset_intel.py notify --force   # ignore the cooldown
```

Inside Docker use the collector container:

```bash
docker compose run --rm collector python asset_intel.py discover -s hackerone -p example
docker compose run --rm collector python asset_intel.py notify
```

---

## API endpoints (`/api/v2.1`, throttle 120/min)

```
GET  /assets                           list (type, scope, status, provider, program, q, sort, direction, page, per_page)
GET  /assets/statistics                global KPIs + distributions + recent events
GET  /assets/{id}                      asset detail
GET  /assets/{id}/history              event timeline (paginated)
GET  /assets/{id}/relationships        edges + batch-loaded endpoint assets
GET  /assets/{id}/observations         provider observation history
GET  /assets/{id}/technologies         technology observations
GET  /assets/{id}/certificates         linked certificates
GET  /assets/{id}/dns                  DNS history (record_type filter)

GET  /programs/{id}/assets             assets of one program (filters as above)
GET  /programs/{id}/assets/statistics  per-program KPIs

GET  /discovery/jobs                   job list (status, program)
GET  /discovery/jobs/{id}              job detail
POST /discovery/jobs                   queue a passive job (idempotent; 201/200)
POST /discovery/jobs/{id}/cancel       cancel QUEUED/RUNNING (409 otherwise)
GET  /discovery/sources                provider health counters

GET  /relationships                    edge list (type, provider)
GET  /relationships/graph              bounded BFS (asset_id, depth<=3, limit<=300, type)

GET  /asset-events                     event stream (event_type, asset, program, since)
GET  /asset-events/statistics          totals and per-type 24h/7d counters

GET  /certificates                     certificate inventory (q, expiring_days)
GET  /certificates/{id}                certificate detail
GET  /dns-records                      DNS observations (hostname, record_type, q)
GET  /technologies                     technology inventory (category, q)
```

All responses use the standard Laravel envelope documented in
`docs/API.md`. `POST /discovery/jobs` validates that the target is an
explicit wildcard in-scope root and that every provider is on the
passive allowlist (`config/watchtower.php` → `asset_providers`).

---

## Dashboard pages

| Route                  | Page |
|------------------------|------|
| `/assets`              | Overview: KPIs, type/scope distributions, recent events |
| `/assets/inventory`    | Searchable/filterable/sortable table, CSV/JSON export |
| `/assets/:id`          | Detail: metadata, relationships, DNS, certificates, technologies, observations, events |
| `/assets/graph`        | Interactive relationship graph (zoom, pan, select, filter, expand) |
| `/assets/dns`          | DNS intelligence + recent DNS change events |
| `/assets/certificates` | Certificate inventory with expiry filters |
| `/assets/technologies` | Technology inventory with categories and confidence |
| `/assets/jobs`         | Queue/cancel/monitor discovery jobs + provider health |

---

## Environment variables

| Variable                        | Default | Purpose |
|---------------------------------|---------|---------|
| `ASSET_NOTIFY_EVENTS`           | important events | digest event-type filter (comma separated, lowercase) |
| `ASSET_NOTIFY_MAX_ITEMS`        | `30`    | max lines per digest message |
| `ASSET_NOTIFY_COOLDOWN_SECONDS` | `900`   | minimum seconds between digests |
| `ASSET_INACTIVE_AFTER_MISSES`   | `3`     | missed cycles before `INACTIVE` |
| `ASSET_CERT_EXPIRY_DAYS`        | `30`    | `CERTIFICATE_EXPIRING` horizon |
| `WATCHTOWER_ASSET_PROVIDERS`    | passive list | providers the API accepts for jobs |
| `DISCOVERY_*_KEY`               | —       | keys for credentialed providers (never hardcode) |

Telegram/Discord configuration is unchanged (`TELEGRAM_BOT_TOKEN`,
`TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`).

---

## Troubleshooting

- **`provider X is not usable`** — run `python asset_intel.py providers`;
  binaries must be on PATH (the collector image builds subfinder), keyed
  providers need their `DISCOVERY_*_KEY`.
- **Job stays QUEUED** — API-created jobs are executed by the collector:
  run `python asset_intel.py discover -s SOURCE -p SLUG` (or schedule it).
- **No DNS data** — DNS resolution is active and only runs for
  `IN_SCOPE` assets when explicitly invoked with `allow_active=True`;
  it is never triggered by the API or default CLI commands.
- **No notifications** — check `asset_intel.py notify` output: it reports
  `no notification channels configured`, `cooldown active` or
  `no pending events`.
- **Duplicate-looking assets** — identity is type-scoped: `nginx` as a
  TECHNOLOGY and `nginx` as a DISCOVERY_SOURCE are intentionally two
  assets.
- **Index conflicts on existing data** — index creation is additive; if
  a legacy collection contains duplicates for a new unique index, the
  engine logs a warning and continues (clean the duplicates, then
  restart to get the index).

## Tests

```bash
# Python (58 pre-existing + 63 new)
cd Watch-Tower-Python-Core && python -m pytest tests/ -q

# Laravel (validation tests run standalone; data tests need MongoDB)
cd Watch-Tower-Laravel-Core && php artisan test

# Frontend
cd Watch-Tower-Vue-Js-Core && npm test && npm run build
```
