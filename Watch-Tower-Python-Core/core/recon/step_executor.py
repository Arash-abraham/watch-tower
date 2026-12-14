"""Step executor: one handler per step type, shared authorization discipline.

Handlers receive a :class:`RunContext` and mutate it (candidates, services,
endpoints, counters). The engine owns lifecycle/status transitions; this
module owns *work*. Every network operation goes through the Scope
Authorization Gate immediately before it happens.
"""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable

from core.diff import utcnow
from core.recon import policy_engine, target_validator
from core.recon.artifact_manager import store_artifact
from core.recon.audit_logger import audit
from core.recon.event_publisher import publish_event
from core.recon.models import (
    ARTIFACT_DNS_RECORDS, ARTIFACT_ENDPOINTS, ARTIFACT_HTTP_SERVICES,
    ARTIFACT_SAFE_CHECK_FINDINGS, ARTIFACT_SUBDOMAINS, ARTIFACT_TECHNOLOGIES,
    ARTIFACT_URLS, EVENT_ENDPOINT_DISCOVERED, EVENT_HTTP_SERVICE_DISCOVERED,
    EVENT_SAFE_CHECK_FINDING,
)
from core.recon.rate_limiter import TokenBucket
from core.recon.scope_gate import ScopeAuthorizationError, ScopeAuthorizationGate
from core.recon import kill_switch

log = logging.getLogger(__name__)

MAX_PUBLISHED_EVENTS_PER_RUN = 50


class StepError(RuntimeError):
    """A step failed. ``optional`` on the step decides whether the run aborts."""


def _cancel_check_from(db, run_id) -> Callable[[], bool]:
    def _check() -> bool:
        try:
            if kill_switch.is_engaged(db):
                return True
            run = db["workflow_runs"].find_one({"_id": run_id}, {"cancel_requested": 1})
            return bool(run and run.get("cancel_requested"))
        except Exception:  # noqa: BLE001 - fail closed
            return True
    return _check


class RunContext:
    """Mutable execution context shared between steps of one run."""

    def __init__(self, db, run: dict, definition: dict, program: dict | None,
                 policy: dict, gate: ScopeAuthorizationGate | None):
        self.db = db
        self.run = run
        self.definition = definition
        self.program = program
        self.policy = policy
        self.gate = gate
        self.run_id = run["_id"]
        self.workflow_key = run.get("workflow_key") or "workflow"
        self.program_id = run.get("program_id")
        self.candidates: list[dict] = []     # discovery output, pre-normalization
        self.validated: list[dict] = []      # scope-validated targets
        self.dns_records: list[dict] = []
        self.services: list[dict] = []
        self.endpoints: list[dict] = []
        self.safe_findings: list[dict] = []
        self.new_assets: list[dict] = []
        self.events_published = 0
        self.targets_attempted = 0
        self.targets_succeeded = 0
        self.targets_failed = 0
        self.warnings: list[str] = []
        self.rate_limiter = TokenBucket(float(policy.get("max_requests_per_second", 2.0)))

    def cancelled(self) -> bool:
        return _cancel_check_from(self.db, self.run_id)()

    def warn(self, message: str) -> None:
        if len(self.warnings) < 50:
            self.warnings.append(str(message)[:300])


# ---------------------------------------------------------------------------
# handlers
# ---------------------------------------------------------------------------

def step_load_scope(ctx: RunContext, step: dict) -> dict:
    if ctx.gate is None or ctx.gate.evaluator is None:
        # fail closed: without a verified snapshot nothing may be authorized
        raise StepError("no scope snapshot available for this program — refusing to proceed")
    snapshot_version = getattr(ctx.gate.evaluator, "version_number", None)
    return {"scope_version": snapshot_version, "authorization": "loaded"}


def step_load_assets(ctx: RunContext, step: dict) -> dict:
    program_id = ctx.program_id
    if program_id is None:
        raise StepError("load_assets requires a program (target_selection=program_in_scope)")
    config = step.get("config") or {}
    require_status = config.get("scope_status", "IN_SCOPE")
    cap = int(step.get("config", {}).get("max_assets") or ctx.policy.get("max_targets_per_execution", 200))
    query: dict = {"asset_type": {"$in": ["DOMAIN", "SUBDOMAIN"]}, "status": "ACTIVE"}
    if require_status:
        query["scope_status"] = require_status
    query["program_ids"] = program_id
    loaded = 0
    for asset in ctx.db["assets"].find(query).limit(cap * 2):
        if loaded >= cap:
            break
        host = target_validator.normalize_host(asset.get("canonical_value") or "")
        if not host:
            continue
        ctx.candidates.append({
            "type": "hostname", "value": host,
            "asset_id": asset.get("_id"),
            "asset_type": asset.get("asset_type", "SUBDOMAIN"),
            "scope_status": asset.get("scope_status"),
            "source": "inventory",
        })
        loaded += 1
    return {"assets_loaded": loaded}


def _discovery_roots(ctx: RunContext) -> list[str]:
    """Roots authorized for passive discovery (Module 02 rules + program scope)."""
    roots: list[str] = []
    program = ctx.program or {}
    try:
        from core.discovery import scope_roots

        derived, _exclusions = scope_roots(program)
        roots.extend(sorted(derived))
    except Exception as exc:  # noqa: BLE001 - malformed program scope fails closed
        log.warning("scope_roots failed for program %s: %s", program.get("_id"), exc)
    if not roots:
        # Fall back to in-scope DOMAIN assets from the inventory.
        if ctx.program_id is not None:
            for asset in ctx.db["assets"].find(
                    {"program_ids": ctx.program_id, "asset_type": "DOMAIN",
                     "status": "ACTIVE", "scope_status": "IN_SCOPE"}).limit(25):
                host = target_validator.normalize_host(asset.get("canonical_value") or "")
                if host:
                    roots.append(host)
    # Explicit exclusions from policy apply to roots as well.
    filtered = []
    for root in dict.fromkeys(roots):
        if policy_engine.check_target(ctx.policy, root):
            continue
        filtered.append(root)
    return filtered[:25]


def step_passive_subdomains(ctx: RunContext, step: dict) -> dict:
    from core.recon.adapters import default_adapters

    config = step.get("config") or {}
    requested = [str(t).lower() for t in (config.get("tools") or ["crtsh"])]
    roots = _discovery_roots(ctx)
    if not roots:
        ctx.warn("no in-scope discovery roots could be derived; discovery skipped")
        return {"roots": 0, "candidates": 0, "tools": {}}

    adapters = default_adapters()
    tool_status: dict[str, str] = {}
    found: list[dict] = []
    cancel = _cancel_check_from(ctx.db, ctx.run_id)

    for root in roots:
        for tool in requested:
            if cancel():
                tool_status[tool] = "cancelled"
                break
            adapter = adapters.get(tool)
            if adapter is None:
                tool_status[tool] = "unknown-tool"
                continue
            if not policy_engine.tool_allowed(ctx.policy, tool):
                tool_status[tool] = "denied-by-policy"
                ctx.warn(f"tool {tool} denied by execution policy")
                continue
            result = adapter.run({"domain": root}, config=config, policy=ctx.policy,
                                 timeout=step.get("timeout_seconds"), cancel_check=cancel)
            tool_status[tool] = result.status.lower()
            if result.status == "UNAVAILABLE":
                ctx.warn(f"tool {tool} is not installed; skipped")
                continue
            if result.status not in ("SUCCESS",):
                if result.errors:
                    ctx.warn(f"tool {tool}: {result.errors[0]}")
            for record in result.records:
                host = target_validator.normalize_host(record.get("hostname") or "")
                if host and (host == root or host.endswith("." + root)):
                    found.append({"type": "hostname", "value": host,
                                  "source": record.get("source") or tool,
                                  "root": root})
    ctx.candidates.extend(found)
    artifact = store_artifact(ctx.db, run_id=ctx.run_id, step_id=step["id"],
                              program_id=ctx.program_id, workflow_id=ctx.definition.get("_id"),
                              artifact_type=ARTIFACT_SUBDOMAINS,
                              name="passive-subdomains",
                              records=found[:500])
    return {"roots": len(roots), "candidates": len(found), "tools": tool_status,
            "artifact_id": str(artifact["_id"]) if artifact else None}


def step_collect_urls(ctx: RunContext, step: dict) -> dict:
    from core.recon.adapters import default_adapters

    config = step.get("config") or {}
    requested = [str(t).lower() for t in (config.get("tools") or ["gau", "waybackurls"])]
    max_per_host = int(config.get("max_urls_per_host", 500))
    cap = int(ctx.policy.get("max_targets_per_execution", 200))

    hosts = sorted({c["value"] for c in ctx.validated or ctx.candidates
                    if c.get("type") == "hostname"})[:cap]
    if not hosts:
        return {"urls": 0, "note": "no hosts to query"}

    adapters = default_adapters()
    cancel = _cancel_check_from(ctx.db, ctx.run_id)
    urls: list[dict] = []
    per_host_count: dict[str, int] = {}
    tool_status: dict[str, str] = {}
    for root in _discovery_roots(ctx) or hosts[:25]:
        for tool in requested:
            adapter = adapters.get(tool)
            if adapter is None or not policy_engine.tool_allowed(ctx.policy, tool):
                tool_status[tool] = "denied-or-unknown"
                continue
            if cancel():
                tool_status[tool] = "cancelled"
                break
            result = adapter.run({"domain": root}, config=config, policy=ctx.policy,
                                 timeout=step.get("timeout_seconds"), cancel_check=cancel)
            tool_status[tool] = result.status.lower()
            for record in result.records:
                url = record.get("url") or ""
                parsed = target_validator.split_url(url)
                if not parsed:
                    continue
                host = parsed["host"]
                per_host_count[host] = per_host_count.get(host, 0) + 1
                if per_host_count[host] > max_per_host:
                    continue
                if not (host == root or host.endswith("." + root)):
                    continue  # never collect off-scope hosts from public archives
                urls.append({"type": "url", "value": url, "host": host,
                             "source": record.get("source") or tool})
    ctx.candidates.extend(urls)
    store_artifact(ctx.db, run_id=ctx.run_id, step_id=step["id"],
                   program_id=ctx.program_id, workflow_id=ctx.definition.get("_id"),
                   artifact_type=ARTIFACT_URLS, name="collected-urls",
                   records=urls[:500])
    return {"urls": len(urls), "tools": tool_status}


def step_normalize(ctx: RunContext, step: dict) -> dict:
    normalized: list[dict] = []
    dropped = 0
    for candidate in ctx.candidates:
        ctype = candidate.get("type")
        if ctype == "url":
            parsed = target_validator.split_url(candidate.get("value", ""))
            if not parsed:
                dropped += 1
                continue
            normalized.append({**candidate, "value": f"{parsed['scheme']}://{parsed['host']}{parsed['path']}",
                               "host": parsed["host"]})
        else:
            host = target_validator.normalize_host(candidate.get("value", ""))
            if not host:
                dropped += 1
                continue
            normalized.append({**candidate, "value": host, "host": host})
    ctx.candidates = normalized
    return {"normalized": len(normalized), "dropped": dropped}


def step_deduplicate(ctx: RunContext, step: dict) -> dict:
    seen: set[tuple] = set()
    unique: list[dict] = []
    for candidate in ctx.candidates:
        if candidate.get("type") == "url":
            key = ("url", candidate.get("value"))
        else:
            key = ("host", candidate.get("value"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    before = len(ctx.candidates)
    ctx.candidates = unique
    return {"before": before, "after": len(unique), "deduplicated": before - len(unique)}


def step_scope_validate(ctx: RunContext, step: dict) -> dict:
    assert ctx.gate is not None, "scope gate required"
    validated: list[dict] = []
    rejected = 0
    for candidate in ctx.candidates:
        if ctx.cancelled():
            break
        if candidate.get("type") == "url":
            host = candidate.get("host") or (target_validator.split_url(candidate.get("value") or "")
                                             or {}).get("host")
        else:
            host = candidate.get("value")
        if not host:
            rejected += 1
            continue
        try:
            decision = ctx.gate.authorize(host, "SUBDOMAIN", operation="scope_validate",
                                          run_id=ctx.run_id, resolve=False)
        except ScopeAuthorizationError:
            rejected += 1
            continue
        validated.append({**candidate, "scope_status": decision.get("scope_status")})
    ctx.validated = validated
    return {"validated": len(validated), "rejected": rejected}


def step_dns_resolve(ctx: RunContext, step: dict) -> dict:
    config = step.get("config") or {}
    tool = str(config.get("tool", "auto")).lower()
    assert ctx.gate is not None
    hosts = sorted({c.get("host") or c.get("value") for c in ctx.validated})
    cap = int(ctx.policy.get("max_targets_per_execution", 200))
    hosts = [h for h in hosts if h][:cap]
    records: list[dict] = []
    failed = 0

    dnsx = _adapter_if_available("dnsx", tool == "dnsx" or (tool == "auto"))
    if dnsx is not None and tool in ("auto", "dnsx"):
        cancel = _cancel_check_from(ctx.db, ctx.run_id)
        result = dnsx.run({"targets": hosts}, config=config, policy=ctx.policy,
                          timeout=step.get("timeout_seconds"), cancel_check=cancel)
        for record in result.records:
            host = target_validator.normalize_host(record.get("hostname") or "")
            if host:
                if target_validator.is_public_ip(str(record.get("value") or "")):
                    records.append({"hostname": host, "record_type": record.get("record_type", "A"),
                                    "value": str(record.get("value")), "source": "dnsx"})
        if result.status not in ("SUCCESS",):
            ctx.warn(f"dnsx: {result.errors[0] if result.errors else result.status}")
        unresolved = {h for h in hosts if h not in {r["hostname"] for r in records}}
        failed += len(unresolved)
    else:
        if tool == "dnsx":
            ctx.warn("dnsx requested but not installed; using internal resolver")
        resolver = ctx.gate.resolver
        for host in hosts:
            if ctx.cancelled():
                break
            try:
                ips = list(resolver(host))
                ctx.gate.assert_public_ips(host, ips)
                for ip in ips:
                    records.append({"hostname": host, "record_type": "A" if ":" not in ip else "AAAA",
                                    "value": ip, "source": "builtin-resolver"})
            except ScopeAuthorizationError:
                failed += 1
            except Exception:  # noqa: BLE001 - DNS failures are per-target
                failed += 1
    ctx.dns_records = records
    ctx.targets_attempted += len(hosts)
    ctx.targets_succeeded += len(hosts) - failed
    ctx.targets_failed += failed
    store_artifact(ctx.db, run_id=ctx.run_id, step_id=step["id"],
                   program_id=ctx.program_id, workflow_id=ctx.definition.get("_id"),
                   artifact_type=ARTIFACT_DNS_RECORDS, name="dns-records",
                   records=records[:500])
    return {"resolved": len(hosts) - failed, "failed": failed,
            "records": len(records), "tool": "dnsx" if dnsx is not None and tool in ("auto", "dnsx") else "builtin"}


def step_http_probe(ctx: RunContext, step: dict) -> dict:
    config = step.get("config") or {}
    tool = str(config.get("tool", "auto")).lower()
    assert ctx.gate is not None
    hosts = sorted({c.get("host") or c.get("value") for c in ctx.validated})
    cap = int(ctx.policy.get("max_targets_per_execution", 200))
    hosts = [h for h in hosts if h][:cap]
    services: list[dict] = []
    failed = 0

    httpx = _adapter_if_available("httpx", True)
    use_httpx = httpx is not None and tool in ("auto", "httpx") and policy_engine.active_tool_allowed(ctx.policy, "httpx")
    if use_httpx:
        cancel = _cancel_check_from(ctx.db, ctx.run_id)
        result = httpx.run({"targets": hosts}, config=config, policy=ctx.policy,
                           timeout=step.get("timeout_seconds"), cancel_check=cancel)
        for record in result.records:
            url = record.get("url") or ""
            parsed = target_validator.split_url(url) if url else None
            host = (parsed or {}).get("host") or record.get("host")
            if host:
                try:
                    ctx.gate.authorize(host, "SUBDOMAIN", operation="http_probe:verify",
                                       run_id=ctx.run_id, resolve=False)
                except ScopeAuthorizationError:
                    continue  # never keep results for hosts that fail scope now
                record["type"] = "http_service"
                services.append(record)
        if result.status not in ("SUCCESS",):
            ctx.warn(f"httpx: {result.errors[0] if result.errors else result.status}")
        responded = {s.get("host") for s in services}
        failed = len([h for h in hosts if h not in responded])
    else:
        if tool == "httpx":
            ctx.warn("httpx requested but not installed; using internal prober")
        from core.recon import http_probe

        def _probe(host):
            return http_probe.probe_host(ctx.gate, host, policy=ctx.policy,
                                         cancel_check=ctx.cancelled,
                                         rate_limiter=ctx.rate_limiter,
                                         run_id=ctx.run_id)
        workers = max(1, min(int(ctx.policy.get("max_concurrency", 4)), 8))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_probe, host): host for host in hosts}
            for future in as_completed(futures):
                if ctx.cancelled():
                    break
                try:
                    services.extend(future.result())
                except ScopeAuthorizationError as exc:
                    failed += 1
                    ctx.warn(f"probe denied: {str(exc)[:200]}")
                except Exception:  # noqa: BLE001 - one bad host must not kill the run
                    failed += 1
    ctx.services = services
    ctx.targets_attempted += len(hosts)
    ctx.targets_succeeded += len(hosts) - failed
    ctx.targets_failed += failed
    store_artifact(ctx.db, run_id=ctx.run_id, step_id=step["id"],
                   program_id=ctx.program_id, workflow_id=ctx.definition.get("_id"),
                   artifact_type=ARTIFACT_HTTP_SERVICES, name="http-services",
                   records=services[:500])
    return {"services": len(services), "failed": failed,
            "tool": "httpx" if use_httpx else "internal"}


def step_endpoint_discovery(ctx: RunContext, step: dict) -> dict:
    config = step.get("config") or {}
    tool = str(config.get("tool", "katana")).lower()
    assert ctx.gate is not None
    service_urls = [s.get("url") or s.get("final_url") for s in ctx.services or []]
    service_urls = [u for u in service_urls if u][:20]  # bounded
    if not service_urls:
        return {"endpoints": 0, "note": "no responding services to crawl"}

    from core.recon.adapters import default_adapters

    adapter = default_adapters().get(tool)
    if adapter is None:
        return {"endpoints": 0, "note": f"unknown tool {tool!r}"}
    if not policy_engine.active_tool_allowed(ctx.policy, tool):
        ctx.warn(f"{tool} is not permitted by the execution policy; endpoint discovery skipped")
        return {"endpoints": 0, "note": "denied-by-policy"}
    if not adapter.check_available().get("installed"):
        ctx.warn(f"{tool} is not installed; endpoint discovery skipped")
        return {"endpoints": 0, "note": "tool-unavailable"}

    cancel = _cancel_check_from(ctx.db, ctx.run_id)
    endpoints: list[dict] = []
    for url in service_urls:
        if cancel():
            break
        parsed = target_validator.split_url(url)
        if not parsed:
            continue
        try:
            ctx.gate.authorize(parsed["host"], "SUBDOMAIN", operation="endpoint_discovery",
                               run_id=ctx.run_id, resolve=True)
        except ScopeAuthorizationError as exc:
            ctx.warn(f"endpoint discovery denied for {url}: {str(exc)[:150]}")
            continue
        result = adapter.run({"url": url}, config=config, policy=ctx.policy,
                             timeout=step.get("timeout_seconds"), cancel_check=cancel)
        for record in result.records:
            host = record.get("host")
            if host:
                try:
                    ctx.gate.authorize(host, "SUBDOMAIN", operation="endpoint_discovery:verify",
                                       run_id=ctx.run_id, resolve=False)
                except ScopeAuthorizationError:
                    continue  # discard out-of-scope URLs returned by the tool
            endpoints.append(record)
    ctx.endpoints = endpoints
    store_artifact(ctx.db, run_id=ctx.run_id, step_id=step["id"],
                   program_id=ctx.program_id, workflow_id=ctx.definition.get("_id"),
                   artifact_type=ARTIFACT_ENDPOINTS, name="endpoints",
                   records=endpoints[:500])
    return {"endpoints": len(endpoints)}


def step_technology_enrich(ctx: RunContext, step: dict) -> dict:
    config = step.get("config") or {}
    max_assets = int(config.get("max_assets", 50))
    assert ctx.gate is not None
    target_ids = [c.get("asset_id") for c in ctx.validated if c.get("asset_id")]
    query: dict = {"asset_type": {"$in": ["DOMAIN", "SUBDOMAIN"]}, "status": "ACTIVE"}
    if target_ids:
        query = {"_id": {"$in": target_ids}}
    elif ctx.program_id is not None:
        query["program_ids"] = ctx.program_id
        query["scope_status"] = "IN_SCOPE"
    assets = list(ctx.db["assets"].find(query).limit(max_assets))

    from core.technology_intelligence.engine import TechnologyIntelligenceEngine

    engine = TechnologyIntelligenceEngine(ctx.db)
    processed = detections = denied = failed = 0
    artifact_records: list[dict] = []
    for asset in assets:
        if ctx.cancelled():
            break
        host = asset.get("canonical_value")
        if not host:
            continue
        try:
            ctx.gate.authorize(host, asset.get("asset_type", "SUBDOMAIN"),
                               operation="technology_enrich", run_id=ctx.run_id, resolve=False)
        except ScopeAuthorizationError:
            denied += 1
            continue
        try:
            result = engine.fingerprint_asset(asset, program_id=ctx.program_id)
        except Exception as exc:  # noqa: BLE001 - Module 03 is fault-isolated per asset
            failed += 1
            log.warning("fingerprint failed for %s: %s", host, exc)
            continue
        processed += 1
        # fingerprint_asset resolves to a summary dict (counts), not the
        # detections themselves — report the count and read the freshly
        # persisted observations for the artifact preview.
        detections += int((result or {}).get("technologies") or 0)
        from core.technology_intelligence.store import TECHNOLOGY_OBSERVATIONS

        for obs in ctx.db[TECHNOLOGY_OBSERVATIONS].find(
                {"asset_id": asset.get("_id"), "status": "ACTIVE"},
                {"technology": 1, "version": 1, "confidence": 1}).sort(
                "updated_at", -1).limit(20):
            artifact_records.append({"asset_id": asset.get("_id"), "hostname": host,
                                     "technology": obs.get("technology"),
                                     "version": obs.get("version"),
                                     "confidence": obs.get("confidence"),
                                     "type": "technology"})
    store_artifact(ctx.db, run_id=ctx.run_id, step_id=step["id"],
                   program_id=ctx.program_id, workflow_id=ctx.definition.get("_id"),
                   artifact_type=ARTIFACT_TECHNOLOGIES, name="technology-enrichment",
                   records=artifact_records[:500])
    return {"assets_processed": processed, "detections": detections,
            "denied": denied, "failed": failed}


def step_safe_checks(ctx: RunContext, step: dict) -> dict:
    config = step.get("config") or {}
    tool = str(config.get("tool", "nuclei")).lower()
    policy = ctx.policy
    assert ctx.gate is not None

    if not policy.get("nuclei_enabled"):
        ctx.warn("nuclei is disabled in the execution policy — safe_checks refused to run")
        return {"findings": 0, "note": "nuclei-disabled"}

    template_ids = [str(t) for t in (config.get("template_ids") or [])]
    if not template_ids:
        template_ids = list(policy.get("permitted_template_ids") or [])
    if not template_ids:
        ctx.warn("no permitted template ids configured — safe_checks refused to run")
        return {"findings": 0, "note": "no-templates-configured"}

    from core.recon.adapters.service import NUCLEI_APPROVED_TEMPLATES
    from core.recon.adapters import default_adapters

    adapter = default_adapters().get(tool)
    if adapter is None:
        raise StepError(f"unknown tool {tool!r}")

    targets = [s.get("url") or s.get("final_url") for s in ctx.services or []]
    if not targets:  # fall back to https base URLs of validated hosts
        targets = [f"https://{c.get('host') or c.get('value')}" for c in ctx.validated
                   if (c.get('host') or c.get('value'))]
    cap = min(int(policy.get("max_targets_per_execution", 25)), 25)
    targets = targets[:cap]

    cancel = _cancel_check_from(ctx.db, ctx.run_id)
    findings: list[dict] = []
    denied = 0
    for url in targets:
        if cancel():
            break
        parsed = target_validator.split_url(url)
        if not parsed:
            continue
        try:
            ctx.gate.authorize_url(url, operation="safe_checks",
                                   run_id=ctx.run_id, resolve=True, policy=policy)
        except ScopeAuthorizationError:
            denied += 1
            continue
        result = adapter.run({"url": url}, config={**config, "template_ids": template_ids},
                             policy=policy, timeout=step.get("timeout_seconds"),
                             cancel_check=cancel)
        if result.status == "DENIED":
            denied += 1
            ctx.warn(f"safe checks denied for {url}: {result.errors[0] if result.errors else 'policy'}")
            continue
        for record in result.records:
            findings.append({**record, "template_id": record.get("id"),
                             "template_version": NUCLEI_APPROVED_TEMPLATES.get(
                                 str(record.get("id")), {}).get("category"),
                             "type": "safe_check_finding"})
    ctx.safe_findings = findings
    store_artifact(ctx.db, run_id=ctx.run_id, step_id=step["id"],
                   program_id=ctx.program_id, workflow_id=ctx.definition.get("_id"),
                   artifact_type=ARTIFACT_SAFE_CHECK_FINDINGS, name="safe-check-findings",
                   records=findings[:500])
    return {"findings": len(findings), "denied": denied, "templates": template_ids}


def step_store_assets(ctx: RunContext, step: dict) -> dict:
    from core.asset_intelligence.engine import AssetIntelligenceEngine

    engine = AssetIntelligenceEngine(ctx.db)
    program = ctx.program or {}
    created = rediscovered = associated = 0
    now = utcnow()
    for candidate in ctx.validated:
        if candidate.get("type") != "hostname":
            continue
        host = candidate.get("value")
        before = ctx.db["assets"].find_one(
            {"asset_type": "SUBDOMAIN", "canonical_value": host}, {"_id": 1})
        asset = engine.upsert_asset("SUBDOMAIN", host, providers=[f"recon:{ctx.workflow_key}"],
                                    confidence=0.75, now=now,
                                    metadata={"discovered_by": "recon-workflow",
                                              "source_run_id": str(ctx.run_id)})
        if asset is None:
            continue
        if before is None:
            created += 1
            ctx.new_assets.append(asset)
        else:
            rediscovered += 1
        try:
            engine.associate_program(asset, program, candidate.get("scope_status") or "IN_SCOPE",
                                     {"evidence": "recon-workflow", "run_id": str(ctx.run_id)},
                                     now=now)
            associated += 1
        except Exception:  # noqa: BLE001 - association failure must not drop the asset
            log.exception("failed to associate asset %s with program", host)
    ctx.new_assets = ctx.new_assets or []
    ctx.run["discovered_assets"] = len(ctx.new_assets)
    return {"created": created, "rediscovered": rediscovered, "associated": associated}


def step_update_assets(ctx: RunContext, step: dict) -> dict:
    """Persist HTTP observations + light metadata on existing asset records."""
    from core.asset_intelligence.models import Observation

    updated = 0
    for service in ctx.services:
        host = service.get("host")
        if not host:
            continue
        asset = ctx.db["assets"].find_one(
            {"asset_type": {"$in": ["SUBDOMAIN", "DOMAIN"]}, "canonical_value": host},
            {"_id": 1})
        if not asset:
            continue
        from core.asset_intelligence.engine import AssetIntelligenceEngine
        engine = AssetIntelligenceEngine(ctx.db)
        engine.record_observation(asset["_id"], Observation(
            provider="recon-workflow", asset_type="HTTP_SERVICE",
            value=str(service.get("url") or service.get("final_url") or host)[:2000],
            confidence=0.7,
            metadata={"status_code": service.get("status_code"),
                      "title": service.get("title"),
                      "server": service.get("server"),
                      "content_type": service.get("content_type"),
                      "workflow_run_id": str(ctx.run_id)},
        ))
        ctx.db["assets"].update_one(
            {"_id": asset["_id"]},
            {"$set": {"metadata.http": {
                "status_code": service.get("status_code"),
                "title": service.get("title"),
                "url": service.get("url") or service.get("final_url"),
                "observed_at": utcnow(),
            }, "updated_at": utcnow()}})
        updated += 1
    return {"assets_updated": updated, "services": len(ctx.services)}


def step_publish_events(ctx: RunContext, step: dict) -> dict:
    published = merged = 0

    def _publish(**kwargs):
        nonlocal published, merged
        if ctx.events_published >= MAX_PUBLISHED_EVENTS_PER_RUN:
            return
        outcome = publish_event(ctx.db, run_id=ctx.run_id,
                                workflow_key=ctx.workflow_key,
                                program_id=ctx.program_id, **kwargs)
        if outcome == "created":
            published += 1
            ctx.events_published += 1
        elif outcome == "merged":
            merged += 1
            ctx.events_published += 1

    # New assets are intentionally NOT republished here: Module 01's
    # upsert_asset emits asset_events documents that Module 04 ingests
    # through its standard adapter. Duplicating them would double-count.
    for service in ctx.services[:50]:
        host = service.get("host") or ""
        _publish(event_type=EVENT_HTTP_SERVICE_DISCOVERED,
                 asset_id=None, target=host,
                 confidence=0.7, scope_status="IN_SCOPE",
                 new_value={"status_code": service.get("status_code"),
                            "title": service.get("title"),
                            "url": service.get("url") or service.get("final_url")})
    for endpoint in ctx.endpoints[:50]:
        _publish(event_type=EVENT_ENDPOINT_DISCOVERED,
                 asset_id=None, target=endpoint.get("host") or "",
                 confidence=0.6, scope_status="IN_SCOPE",
                 new_value={"url": endpoint.get("url")})
    for finding in ctx.safe_findings[:50]:
        _publish(event_type=EVENT_SAFE_CHECK_FINDING,
                 asset_id=None, target=str(finding.get("url") or "")[:300],
                 confidence=0.65, scope_status="IN_SCOPE",
                 new_value={"template_id": finding.get("template_id"),
                            "severity": finding.get("severity")})
    return {"published": published, "merged": merged,
            "total_events": ctx.events_published}


def step_notify(ctx: RunContext, step: dict) -> dict:
    from core.recon.notifications import send_run_notification

    outcome = send_run_notification(ctx.db, ctx.run_id)
    return outcome


STEP_HANDLERS: dict[str, Callable[[RunContext, dict], dict]] = {}


def _register_handlers() -> None:
    from core.recon import models

    STEP_HANDLERS.update({
        models.STEP_LOAD_SCOPE: step_load_scope,
        models.STEP_LOAD_ASSETS: step_load_assets,
        models.STEP_PASSIVE_SUBDOMAINS: step_passive_subdomains,
        models.STEP_COLLECT_URLS: step_collect_urls,
        models.STEP_NORMALIZE: step_normalize,
        models.STEP_DEDUPLICATE: step_deduplicate,
        models.STEP_SCOPE_VALIDATE: step_scope_validate,
        models.STEP_DNS_RESOLVE: step_dns_resolve,
        models.STEP_HTTP_PROBE: step_http_probe,
        models.STEP_ENDPOINT_DISCOVERY: step_endpoint_discovery,
        models.STEP_TECHNOLOGY_ENRICH: step_technology_enrich,
        models.STEP_SAFE_CHECKS: step_safe_checks,
        models.STEP_STORE_ASSETS: step_store_assets,
        models.STEP_UPDATE_ASSETS: step_update_assets,
        models.STEP_PUBLISH_EVENTS: step_publish_events,
        models.STEP_NOTIFY: step_notify,
    })


_register_handlers()


def _adapter_if_available(name: str, want: bool):
    if not want:
        return None
    try:
        from core.recon.adapters import default_adapters

        adapter = default_adapters().get(name)
        if adapter is not None and adapter.check_available().get("installed"):
            return adapter
    except Exception:  # noqa: BLE001
        return None
    return None
