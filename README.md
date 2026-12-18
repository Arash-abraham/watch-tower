# Watch Tower

<p align="center">
  <img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/python/python-original.svg" height="42" />
  &nbsp;&nbsp;
  <img src="https://laravel.com/img/logomark.min.svg" height="42" />
  &nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/vuejs/vuejs-original.svg" height="42" />
</p>

<h1 align="center">Watch Tower</h1>

<p align="center">
  Continuous bounty scope monitoring
  <br>
  Python collector · Laravel API · Vue dashboard
</p>

Watch Tower continuously watches the public bug-bounty datasets (Bugcrowd, HackerOne, YesWeHack,
Intigriti), stores every program's in-scope and out-of-scope assets, detects what
changed since the previous run and tells you about it — on a dashboard and on
Telegram/Discord.

The scope collector only reads public scope definitions. Optional asset discovery reads multiple third-party indexes and is run explicitly by the operator.

<p align="center">
  <img src="img/Neon Watch Tower Monitoring Cycle.png" alt="Watch Tower architecture — datasets → Python collector → MongoDB → Laravel API → Vue dashboard, with Telegram/Discord notifications" width="860" />
</p>

---

## What it actually does

| Capability | Status |
|---|---|
| Fetch + normalise Bugcrowd / HackerOne / YesWeHack / Intigriti | ✅ |
| Store programs, in-scope and out-of-scope assets in MongoDB | ✅ |
| Diff against the previous snapshot, one alert per change | ✅ |
| Telegram + Discord notifications (per-run summary, chunked) | ✅ |
| Scheduler (`--watch`) and one-shot runs (`--once`) | ✅ |
| REST API: programs, changes, stats, sources, subdomains, health | ✅ |
| Dashboard: live stats, program browser, alert feed, sources, monitors | ✅ |
| Subdomain / asset discovery | ✅ opt-in, passive multi-provider discovery for explicit wildcard scopes |
| Smart recon workflows (Module 05) | ✅ authorized, scope-gated, policy-bounded workflow automation with audit trail, schedules and kill switch |
| Authentication (Sanctum tokens) + per-program access grants | ✅ login/logout/me, `api` ability, operator grant admin, deny-by-default program gates |
| Findings workspace (Module 07) | ✅ lifecycle, validation, evidence, notes, duplicates/merge, versioned reports, exports, digest notifications |
| Findings + login UI (Vue) | ✅ `/login`, `/findings`, `/findings/{id}`, operator `/grants` with route guard and 401 handling |

---

## Screenshots

The screenshots below show the running Vue dashboard using the project's **demo API**;
the programs, assets, alerts and health status shown are sample data, not live results.

### Home
![Home page](img/screenshots/home.jpg)

### Dashboard
![Dashboard overview](img/screenshots/dashboard.jpg)

### Applications and sources
![Applications and sources](img/screenshots/sources.jpg)

### Targets and assets
![Targets and assets](img/screenshots/programs.jpg)

### Program details
![Program details and scope inventory](img/screenshots/program-detail.jpg)

### Monitors
![Monitors](img/screenshots/monitors.jpg)

### Alerts
![Alerts](img/screenshots/alerts.jpg)

### Settings
![Settings](img/screenshots/settings.jpg)

---

## Quick start (Docker)

Requirements: Docker with the Compose plugin.

```bash
git clone https://github.com/Arash-abraham/watch-tower.git
cd watch-tower
cp .env.example .env          # edit MONGO_ROOT_PASSWORD / notification tokens if you want
docker compose --profile manual up --build
```

| Service | URL |
|---|---|
| Dashboard | http://localhost:5173 |
| API | http://localhost:8000/api/v2.1/stats |
| API health | http://localhost:8000/api/health |
| MongoDB | `mongodb://root:secret@localhost:27017/?authSource=admin` |

The `manual` profile enables the collector; without it Compose starts only MongoDB, the API and the dashboard.
With this profile the collector starts syncing immediately and then every 30 minutes
(`WATCHTOWER_SCAN_INTERVAL`). The first run only records `program_added`
events, so the alert feed is not flooded on a fresh install.

Stop with `docker compose down` (add `-v` to drop the database volume).

### Opt-in subdomain discovery

After syncing programs, review the program rules and authorization before running discovery.
Discovery is manual and limited to explicit `*.example.com` in-scope entries of one
active program. Exact hostnames do not authorize collecting their subdomains.
By default it combines **Subfinder**, **crt.sh**, and **Common Crawl**, plus
any credentialed providers with a key set in the collector environment.
These are third-party services that may receive the wildcard root. No discovered
hostname is directly queried, resolved or probed by Watch Tower.

```bash
# Docker: sync first, then use the source and slug shown on the program's detail page
docker compose --profile manual run --rm collector python monitor.py --once --sources hackerone --no-notify
docker compose --profile manual run --rm collector python discover.py --source hackerone --program PROGRAM_SLUG

# Local: install Subfinder separately and ensure it is on PATH (or select crtsh only)
cd Watch-Tower-Python-Core
python discover.py --source hackerone --program PROGRAM_SLUG --provider crtsh
```

Use `--provider <id>` to select only specific sources (repeatable).
Use `--subfinder /path/to/subfinder` to choose the binary. The Docker image
includes Subfinder. `--timeout` bounds provider/root lookups (300 seconds by
default; HTTP provider budgets are capped at 45 seconds).

| Provider ID | Data | Collector environment |
|---|---|---|
| `subfinder` | Passive sources bundled with the binary | No key needed to start |
| `crtsh` | Public certificate index | No key |
| `commoncrawl` | URL index of the latest published crawl | No key |
| `securitytrails` | Known DNS subdomains | `DISCOVERY_SECURITYTRAILS_KEY` |
| `dnsdb` | Farsight Passive DNS | `DISCOVERY_DNSDB_KEY` |
| `urlscan` | Existing public search results only (no scan submissions) | `DISCOVERY_URLSCAN_KEY` |
| `chaos` | ProjectDiscovery DNS dataset | `DISCOVERY_CHAOS_KEY` |
| `certspotter` | SSLMate certificate index | `DISCOVERY_CERTSPOTTER_KEY` |
| `virustotal` | VirusTotal's direct subdomain relationship (not recursive) | `DISCOVERY_VIRUSTOTAL_KEY` |

For Docker set keys in the root `.env`; for a local collector use
`Watch-Tower-Python-Core/.env`. Keys are passed to the collector, not the API or
browser. Leave unused keys blank. If an explicitly selected provider is missing
its key, the CLI stops before making requests. Provider plans and quotas may vary.

Paginated lookups read at most three pages per root, and DNSDB requests at most
5,000 rows. A run is marked partial when these bounds truncate a response or a
provider fails while other requests succeed. Names already obtained are retained;
a limit alone does not cause a nonzero exit, but a provider failure does.

Results are filtered against machine-readable exclusions; an unparseable exclusion
blocks collection before requests are made. Wildcard certificate names do not count
as exact hostnames. Observations are deduplicated per program, including `crtsh` results
reported by both run paths, and each source retains its most recent collection time.
Counts exclusive to a collector are relative to what the selected collectors returned
on that run. These counts do not prove independent confirmation or current reachability.

Open **Targets → a program** and select **Subdomains** at the top of the page to see historical names,
source timestamps, search, source filters and the latest run summary. Data is also
available from `/api/v2.1/subdomains`. Older names are not deleted when a source fails,
returns no results, or the program scope changes. Always check current rules separately.
Discovery is not scheduled automatically and does not generate change alerts.

### Enabling notifications

Add the following settings to the repository-root `.env` for Docker, or to
`Watch-Tower-Python-Core/.env` for a local collector. Keep this file private.
Either channel can be configured independently.

```dotenv
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
DISCORD_WEBHOOK_URL=
```

- **Telegram:** Create a bot with BotFather and use its token. Start a private
  chat with the bot, or add it to the group/channel and give it permission to
  post. Set the destination chat ID (preserving its minus sign, if present).
- **Discord:** Create a webhook in the destination channel's integrations and
  use its full URL.

Send a test message to each configured channel without syncing data or connecting
to MongoDB:

```bash
# Docker (from the repository root)
docker compose --profile manual run --rm --no-deps --build collector python monitor.py --test-notifications

# Local (from Watch-Tower-Python-Core, with dependencies installed)
python monitor.py --test-notifications
```

The command exits nonzero if no channel is configured or a configured test fails.
For automatic alerts in Docker, start (or recreate after editing `.env`) the
collector with `docker compose --profile manual up -d --build collector`. For
local operation, restart `python monitor.py --watch` after editing its `.env`.
The `WATCHTOWER_TELEGRAM_ENABLED` and `WATCHTOWER_DISCORD_ENABLED` settings affect
only the dashboard indicators and are not needed to send messages.

New alerts are queued for the channels configured when the change is detected.
A failed channel retries its pending batches on the next normal run without
resending batches already acknowledged for the other channel. `notified` is set
once every queued channel confirms delivery; changes recorded before enabling
notifications are not sent retroactively. `--no-notify` neither queues nor sends
alerts. Set `NOTIFY_ON_FIRST_SEEN=false` before the initial sync to suppress new
program alerts while still recording them. Run a single collector per database;
a partially delivered batch or a failure to save confirmation can result in a
retry of messages the provider already accepted.

---

## Local development (no Docker)

You need: PHP 8.3 with the `mongodb` extension, Composer, Node 22, Python 3.12
and a running MongoDB (the compose file's `mongo` service is enough:
`docker compose up -d mongo`).

### 1. Collector

```bash
cd Watch-Tower-Python-Core
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # DB_PORT defaults to 27017

python monitor.py --once                  # sync everything once
python monitor.py --watch --interval 900  # keep running
python monitor.py --once --sources bugcrowd --no-notify
python monitor.py --once --dry-run        # fetch + normalise, no DB writes
```

### 2. API

```bash
cd Watch-Tower-Laravel-Core
composer install
cp .env.example .env
php artisan key:generate
php artisan migrate
php artisan serve --host=0.0.0.0 --port=8000
```

`DB_URI` must point at the same MongoDB the collector writes to. The API has no
SQL dependency: migrations only create Mongo collections and indexes.

### 3. Dashboard

```bash
cd Watch-Tower-Vue-Js-Core
npm ci
npm run dev        # http://localhost:5173, /api is proxied to :8000
```

Set `VITE_PROXY_TARGET` if the API is not on `http://127.0.0.1:8000`.

---

## API

Base path: `/api/v2.1` (throttled to 120 requests/minute).

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/stats` | Counters, per-source breakdown, last collector run, schedule |
| `GET` | `/sources` | Programs and 24h changes per source |
| `GET` | `/programs` | Paginated programs — filters: `q`, `source`, `active`, `bounty_only`, `conflicts_only`, `sort`, `direction`, `page`, `per_page` |
| `GET` | `/programs/{id}` | One program |
| `POST` | `/programs` | Create a `local` program |
| `PUT` | `/programs/{id}` | Update a program |
| `DELETE` | `/programs/{id}` | Delete a program |
| `GET` | `/changes` | Alert feed — filters: `q`, `source`, `type`, `program`, `since`, `notified`, `page`, `per_page` |
| `GET` | `/changes/count` | Totals (all / 24h / 7d / unnotified) |
| `GET` | `/subdomains` | Historical passive subdomain observations (read-only) |
| `GET` | `/assets` | Unified asset inventory — filters: `type`, `scope`, `status`, `provider`, `program`, `q`, `sort`, `direction` |
| `GET` | `/assets/statistics` | Inventory KPIs, type/scope distributions, recent events |
| `GET` | `/assets/{id}` (+`/history`, `/relationships`, `/observations`, `/technologies`, `/certificates`, `/dns`) | Asset detail sub-resources |
| `GET` | `/programs/{id}/assets` (+`/statistics`) | Assets of one program |
| `GET/POST` | `/discovery/jobs` (+`/{id}`, `/{id}/cancel`, `/sources`) | Queue, inspect and cancel passive discovery jobs |
| `GET` | `/relationships` · `/relationships/graph` | Relationship edges and bounded graph traversal |
| `GET` | `/asset-events` (+`/statistics`) | Historical asset event stream |
| `GET` | `/certificates` · `/dns-records` · `/technologies` | Certificate, DNS and technology inventories |
| `GET/POST` | `/workflows` (+`/{id}`, `/duplicate`, `/enable`, `/disable`, `/validate`, `/preview`, `/execute`, `/statistics`) | Recon workflow catalog and execution enqueue |
| `GET` | `/workflow-runs` (+`/{id}`, `/steps`, `/artifacts`, `/cancel`, `/pause`, `/resume`) | Recon executions, monitoring and control |
| `GET/POST/PATCH/DELETE` | `/workflow-schedules` | Recurring recon schedules (atomic Python-side claims) |
| `GET/PATCH` | `/recon/policy` | Execution & safety policy review (narrowing only; nuclei opt-in is audited) |
| `GET` | `/recon/tools` · `/recon/tools/health` | Tool adapter availability (last engine snapshot) |
| `GET` | `/recon/audit-logs` · `/recon/artifacts` | Authorization/execution audit trail and artifact explorer |
| `GET/POST/DELETE` | `/recon/kill-switch` | Global emergency stop |
| `GET` | `/recon/overview` · `/recon/statistics` | Recon dashboard cards |
| `GET` | `/api/health` | API + MongoDB health |

Full request/response reference: [`docs/API.md`](docs/API.md) and
[`docs/ASSET_INTELLIGENCE.md`](docs/ASSET_INTELLIGENCE.md) and
[`docs/RECON.md`](docs/RECON.md).

---

## Data model

| Collection | Written by | Contents |
|---|---|---|
| `programs` | collector + API (local programs) | `source`, `slug`, `program_name`, `program_url`, `scopes[]`, `outScopes[]`, `meta`, `conflicts[]`, `active`, `first_seen_at`, `last_synced_at` |
| `changes` | collector | `type` (`program_added`, `scope_added`, `scope_removed`, `out_scope_added`, `out_scope_removed`, `program_removed`, `conflict`), `target`, `source`, `detected_at`, `notified` |
| `sync_runs` | collector | one document per run with status, duration and counters |
| `subdomains` | manual discovery | Historical hostname per program; `observations` stores the latest collection time per source |
| `assets` | asset intelligence engine | Unified inventory, unique on `(asset_type, canonical_value)` with scope status, confidence and provider provenance |
| `asset_programs` / `asset_observations` / `asset_relationships` | asset intelligence engine | Program associations, append-only observations, relationship graph |
| `dns_records` / `certificates` / `technologies` | asset intelligence engine | DNS snapshots, certificate inventory (unique fingerprint), technology observations |
| `discovery_jobs` / `discovery_sources` / `asset_events` | engine + API | Idempotent job queue, provider health, historical event stream |
| `workflow_definitions` / `workflow_runs` / `workflow_steps` | engine + API | Workflow catalog and execution state (Module 05) |
| `workflow_artifacts` / `workflow_schedules` | engine + API | Step outputs and recurring schedules (Module 05) |
| `execution_policies` / `execution_audit_logs` / `recon_tool_registry` / `recon_control` | engine + API | Safety policy, authorization audit trail, tool health, kill switch (Module 05) |

The Python core and the Laravel models share this schema — it is the contract
between the two services. The Asset Intelligence schema is documented in
[`docs/ASSET_INTELLIGENCE.md`](docs/ASSET_INTELLIGENCE.md).

---

## Configuration

### Collector (`Watch-Tower-Python-Core/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `MONGO_URI` / `DB_URI` | `mongodb://localhost:27017/` (built from `DB_*`) | MongoDB connection |
| `DB_NAME` | `watch-tower` | Database name |
| `SOURCES` | `bugcrowd,hackerone,yeswehack,intigriti` | Sources to sync |
| `SCAN_INTERVAL_SECONDS` | `1800` | Delay between runs in `--watch` mode |
| `BOUNTY_DATA_BASE_URL` | arkadiyt raw URL | Dataset location |
| `DEACTIVATE_MISSING` | `true` | Mark programs missing from the latest snapshot as inactive |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | — | Telegram channel |
| `DISCORD_WEBHOOK_URL` | — | Discord channel |
| `NOTIFY_ON_FIRST_SEEN` | `true` | Send alerts for newly seen programs |
| `NOTIFY_MAX_ITEMS` | `40` | Maximum events per notification batch (no events are dropped) |
| `WATCH_DIR` | project dir | Folder that contains the local `programs/*.json` files |
| `API_PORT` | `8080` | Health service port |

### API (`Watch-Tower-Laravel-Core/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `DB_CONNECTION` | `mongodb` | Must stay `mongodb` |
| `DB_URI` | `mongodb://127.0.0.1:27017` | Mongo connection string |
| `DB_DATABASE` | `watch-tower` | Database name |
| `FRONTEND_URL` | `*` | Allowed CORS origin |
| `WATCHTOWER_SOURCES` | all sources + `local` | Sources displayed by the dashboard |
| `WATCHTOWER_SCAN_INTERVAL` | `1800` | Shown on the dashboard |

### Dashboard (`Watch-Tower-Vue-Js-Core/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `/api/v2.1` | API base as seen by the browser |
| `VITE_PROXY_TARGET` | `http://127.0.0.1:8000` | Dev-server proxy target |
| `VITE_PORT` | `5173` | Dev-server port |

---

## Asset Intelligence (Module 01)

The Advanced Asset Intelligence Engine adds a unified, historical asset
inventory on top of scope monitoring: subdomain/certificate discovery,
DNS/IP/ASN intelligence, scope-aware classification, a relationship
graph, discovery jobs and notification digests.

```bash
# provider health, scope ingestion, passive discovery, monitoring, digests
docker compose run --rm collector python asset_intel.py providers
docker compose run --rm collector python asset_intel.py ingest-scopes -s hackerone -p example
docker compose run --rm collector python asset_intel.py discover -s hackerone -p example
docker compose run --rm collector python asset_intel.py monitor
docker compose run --rm collector python asset_intel.py notify
```

Dashboard pages live under `/assets` (overview, inventory, detail,
graph, DNS, certificates, technologies, discovery jobs). Full
documentation: [`docs/ASSET_INTELLIGENCE.md`](docs/ASSET_INTELLIGENCE.md).

---

## Scope & Change Intelligence (Module 02)

The Scope Intelligence Engine versions every program's scope as
immutable snapshots, detects and classifies changes (expansion /
restriction / neutral — including semantic changes like
`api.example.com → *.api.example.com`), scores them with explainable
priorities, re-evaluates only the affected assets, and reports the
authorization impact. Failed collections never look like scope
removals, and `UNKNOWN`/`CONFLICT` are never promoted to in-scope.

```bash
# runs automatically with every monitor.py sync; manual tools:
docker compose run --rm collector python scope_intel.py sync
docker compose run --rm collector python scope_intel.py versions -s hackerone -p example
docker compose run --rm collector python scope_intel.py compare -s hackerone -p example -a 1 -b 2
docker compose run --rm collector python scope_intel.py evaluate -s hackerone -p example api.example.com
docker compose run --rm collector python scope_intel.py conflicts
```

Dashboard pages live under `/scope` (overview, timeline, diff viewer,
change detail, rules explorer, conflict center, collection health) and
`/programs/{id}/scope`. Full documentation:
[`docs/SCOPE_INTELLIGENCE.md`](docs/SCOPE_INTELLIGENCE.md).

---

## Technology & Fingerprint Intelligence (Module 03)

The Technology Intelligence Engine detects which technologies run on
inventoried assets (web servers, CDNs, CMS, frameworks, JS libraries,
analytics, hosting, WAFs, …) from passive DNS signals and scope-gated
active fingerprinting (HTTP headers, HTML content, script assets, TLS
metadata). Every detection is evidence-backed with a confidence score
and version precision; changes become an append-only event timeline;
advisory/end-of-life matching produces conservative **review signals —
never confirmed vulnerabilities**. Active fetches are SSRF-hardened
(IP pinning, private-range rejection, redirect re-authorization,
size/time caps) and only ever touch assets that are `IN_SCOPE` at
execution time.

```bash
# runs automatically with every monitor.py cycle; manual tools:
docker compose run --rm collector python tech_intel.py status
docker compose run --rm collector python tech_intel.py fingerprint --program <id> --run
docker compose run --rm collector python tech_intel.py jobs --drain
docker compose run --rm collector python tech_intel.py exposure --recompute
docker compose run --rm collector python tech_intel.py advisories --refresh
docker compose run --rm collector python tech_intel.py signatures --validate
```

Dashboard pages live under `/technology` (overview, inventory, change
timeline, exposure review, fingerprint jobs, per-technology detail),
plus a Technology section on each asset page. Full documentation:
[`docs/TECHNOLOGY_INTELLIGENCE.md`](docs/TECHNOLOGY_INTELLIGENCE.md).

---

## Smart Change Detection & Risk Prioritization (Module 04)

The Smart Intelligence Engine ingests every event from the asset,
scope and technology modules (plus platform changes) into one
canonical, deduplicated event model; flags noise (provider failures,
formatting-only diffs, confidence drift) without deleting anything;
correlates related events across assets, programs, relationships and
time into **intelligence incidents**; and scores each incident with an
explainable, versioned, reproducible priority (0–100). Incidents have
a full lifecycle (acknowledge → investigate → resolve/dismiss →
reopen on new evidence) with audit history, safe scope-respecting
review recommendations, and feedback that tunes only your personal
feed — never global scoring. **A score ranks investigation effort; it
is not exploitability and never grants authorization.**

```bash
# runs automatically with every monitor.py cycle; manual tools:
docker compose run --rm collector python smart_intel.py status
docker compose run --rm collector python smart_intel.py run
docker compose run --rm collector python smart_intel.py incidents --status open
docker compose run --rm collector python smart_intel.py show <incident-id>
docker compose run --rm collector python smart_intel.py digest --hours 24
```

Dashboard pages live under `/intel` (overview, unified event feed with
noise/dead-letter views, incident management, incident detail with
score breakdown and correlation evidence, settings with scoring-model
transparency). Full documentation:
[`docs/INTELLIGENCE_ENGINE.md`](docs/INTELLIGENCE_ENGINE.md).

---

## Smart Reconnaissance & Workflow Orchestration (Module 05)

Watch Tower can run **authorized, scope-gated, fully audited reconnaissance
workflows**: discovery, validation, enrichment and review for assets you are
explicitly authorized to test. Scope is revalidated immediately before every
target contact (fail closed), the execution policy and global kill switch are
enforced independently by the API and the Python engine, nuclei template checks
are off by default and require reviewed allowlisted templates, and every
authorization decision lands in `execution_audit_logs`.

```bash
# runs automatically with every monitor.py cycle; manual tools:
docker compose run --rm collector python recon.py status
docker compose run --rm collector python recon.py list
docker compose run --rm collector python recon.py run http-asset-enrichment --source hackerone --slug example
docker compose run --rm collector python recon.py runs --status COMPLETED
docker compose run --rm collector python recon.py kill --reason "emergency stop"
```

Dashboard pages live under `/recon` (overview, workflow catalog with
execute/preview, run monitoring with steps and artifacts, schedules, policy &
kill-switch settings, audit trail). Full documentation:
[`docs/RECON.md`](docs/RECON.md).

---

## Tests

```bash
cd Watch-Tower-Python-Core
pip install -r requirements-dev.txt
python -m pytest tests/ -q              # recon engine: policy, adapters, validator, engine (mongomock)
python -m unittest discover -s tests -v     # diff, normaliser, sync, asset intelligence (mongomock)

cd ../Watch-Tower-Vue-Js-Core
npm ci && npm test && npm run build         # vitest + production build check

cd ../Watch-Tower-Laravel-Core
composer install && php artisan migrate
php artisan test                    # needs MongoDB; skips (or fails with WATCHTOWER_REQUIRE_MONGO=1) without it
```

CI runs all three (`.github/workflows/ci.yml`). The `api-security-tests` job
starts a `mongo:7` service and runs the auth + findings + evidence
authorization Feature tests against it.

---

## Project layout

```
Watch-Tower-Python-Core/    collector: sources, normaliser, diff, notifier, Mongo layer
Watch-Tower-Laravel-Core/   REST API: models, resources, controllers, migrations
Watch-Tower-Vue-Js-Core/    dashboard: Vue 3 + Vite + Tailwind
docs/                       API reference and reviews
docker-compose.yml          full stack (mongo + api + collector + web)
```

---

## Status

This is an early but working build: the full loop
*fetch → normalise → diff → store → notify → display* runs end to end.
Manual passive subdomain discovery is available, and the Module 7 findings
workspace (API + Vue UI) with token authentication and per-program grants is
in place. See [`docs/PROJECT-REVIEW-FA.md`](docs/PROJECT-REVIEW-FA.md) for a
detailed audit of the current state.

## License

MIT — see [LICENSE](LICENSE).

### Program intelligence and strategy

The `/strategy` dashboard brings together program profiles, evidence-backed
research priority, recommendations, research plans, advisory signals, program
comparison and scoring weights. The Python collector computes snapshots during
its normal cycle (disable with `--no-program-intel`). Scores are relative
research ordering, not vulnerability or payout predictions; scope authorization
must still be verified. See [API documentation](docs/API.md#program-intelligence-and-strategy-module-06)
for endpoints, queue behavior and demo limitations.
