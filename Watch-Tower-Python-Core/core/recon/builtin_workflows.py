"""Built-in workflow definitions (Module 05 §9).

Seeded idempotently on engine start (match on ``builtin_key``).
Built-ins are immutable — duplicate to customise. Workflow E ships
disabled and requires both an explicit enable and
``execution_policies.nuclei_enabled=true`` with an allowlist.
"""

from __future__ import annotations

from core.diff import utcnow
from core.recon.models import (
    BUILTIN_ENDPOINT_INTELLIGENCE, BUILTIN_HTTP_ASSET_ENRICHMENT,
    BUILTIN_PASSIVE_ASSET_DISCOVERY, BUILTIN_SAFE_SECURITY_CHECKS,
    BUILTIN_TECHNOLOGY_REFRESH, TRIGGER_MANUAL,
)
from core.recon.store import WORKFLOW_DEFINITIONS


def builtin_definitions() -> list[dict]:
    defs = []

    defs.append({
        "key": BUILTIN_PASSIVE_ASSET_DISCOVERY,
        "builtin_key": BUILTIN_PASSIVE_ASSET_DISCOVERY,
        "name": "Passive Asset Discovery",
        "description": ("Passive subdomain discovery from public sources for an authorized "
                        "program: collect, normalize, deduplicate, scope-validate, "
                        "store and publish. Never contacts the target directly."),
        "version": "1.0.0",
        "enabled": True,
        "trigger": TRIGGER_MANUAL,
        "target_selection": {"policy": "program_in_scope"},
        "steps": [
            {"id": "load_scope", "type": "load_scope", "name": "Load program scope"},
            {"id": "discover", "type": "passive_subdomains", "name": "Collect passive subdomains",
             "depends_on": ["load_scope"],
             "config": {"tools": ["crtsh", "subfinder", "amass", "findomain"]},
             "retry": {"max_attempts": 1, "backoff_seconds": 5}, "timeout_seconds": 600},
            {"id": "normalize", "type": "normalize", "name": "Normalize results",
             "depends_on": ["discover"]},
            {"id": "deduplicate", "type": "deduplicate", "name": "Deduplicate results",
             "depends_on": ["normalize"]},
            {"id": "scope_validate", "type": "scope_validate", "name": "Validate scope",
             "depends_on": ["deduplicate"]},
            {"id": "store_assets", "type": "store_assets", "name": "Store newly discovered assets",
             "depends_on": ["scope_validate"]},
            {"id": "publish_events", "type": "publish_events", "name": "Publish asset discovery events",
             "depends_on": ["store_assets"]},
            {"id": "notify", "type": "notify", "name": "Notify on significant discoveries",
             "depends_on": ["publish_events"], "optional": True},
        ],
        "execution_policy": {"max_targets_per_execution": 500},
        "notifications": {"on_significant": True},
        "tags": ["passive", "discovery", "builtin"],
    })

    defs.append({
        "key": BUILTIN_HTTP_ASSET_ENRICHMENT,
        "builtin_key": BUILTIN_HTTP_ASSET_ENRICHMENT,
        "name": "HTTP Asset Enrichment",
        "description": ("Resolve and probe verified in-scope domains: DNS validation, "
                        "responding HTTP services, status codes, titles and approved "
                        "technology indicators. Active; authorized targets only, "
                        "strict request limits."),
        "version": "1.0.0",
        "enabled": True,
        "trigger": TRIGGER_MANUAL,
        "target_selection": {"policy": "program_in_scope"},
        "steps": [
            {"id": "load_scope", "type": "load_scope", "name": "Load program scope"},
            {"id": "load_assets", "type": "load_assets", "name": "Load verified in-scope domains",
             "depends_on": ["load_scope"]},
            {"id": "dns_resolve", "type": "dns_resolve", "name": "Resolve and validate destinations",
             "depends_on": ["load_assets"], "config": {"tool": "auto"},
             "retry": {"max_attempts": 1, "backoff_seconds": 5}, "timeout_seconds": 300},
            {"id": "http_probe", "type": "http_probe", "name": "Identify responding HTTP services",
             "depends_on": ["dns_resolve"], "config": {"tool": "auto"},
             "timeout_seconds": 900},
            {"id": "normalize", "type": "normalize", "name": "Normalize response metadata",
             "depends_on": ["http_probe"]},
            {"id": "update_assets", "type": "update_assets", "name": "Update asset records",
             "depends_on": ["normalize"]},
            {"id": "publish_events", "type": "publish_events", "name": "Publish enrichment events",
             "depends_on": ["update_assets"]},
            {"id": "notify", "type": "notify", "name": "Notify on new services",
             "depends_on": ["publish_events"], "optional": True},
        ],
        "execution_policy": {"max_targets_per_execution": 200},
        "notifications": {"on_significant": True},
        "tags": ["active", "enrichment", "builtin"],
    })

    defs.append({
        "key": BUILTIN_ENDPOINT_INTELLIGENCE,
        "builtin_key": BUILTIN_ENDPOINT_INTELLIGENCE,
        "name": "Endpoint Intelligence",
        "description": ("Collect URLs from approved public sources and perform bounded, "
                        "authorized endpoint discovery against in-scope HTTP assets."),
        "version": "1.0.0",
        "enabled": True,
        "trigger": TRIGGER_MANUAL,
        "target_selection": {"policy": "program_in_scope"},
        "steps": [
            {"id": "load_scope", "type": "load_scope", "name": "Load program scope"},
            {"id": "load_assets", "type": "load_assets", "name": "Load authorized HTTP assets",
             "depends_on": ["load_scope"]},
            {"id": "collect_urls", "type": "collect_urls", "name": "Collect URLs from public archives",
             "depends_on": ["load_assets"], "config": {"tools": ["gau", "waybackurls"],
                                                       "max_urls_per_host": 500},
             "timeout_seconds": 600},
            {"id": "endpoint_discovery", "type": "endpoint_discovery",
             "name": "Bounded endpoint discovery", "depends_on": ["load_assets"],
             "config": {"tool": "katana", "depth": 2, "max_response": 100},
             "optional": True, "timeout_seconds": 900},
            {"id": "normalize", "type": "normalize", "name": "Normalize URLs",
             "depends_on": ["collect_urls"]},
            {"id": "deduplicate", "type": "deduplicate", "name": "Deduplicate URLs",
             "depends_on": ["normalize"]},
            {"id": "scope_validate", "type": "scope_validate", "name": "Validate host scope",
             "depends_on": ["deduplicate"]},
            {"id": "publish_events", "type": "publish_events", "name": "Publish endpoint events",
             "depends_on": ["scope_validate"]},
            {"id": "notify", "type": "notify", "name": "Notify on notable endpoints",
             "depends_on": ["publish_events"], "optional": True},
        ],
        "execution_policy": {"max_targets_per_execution": 100},
        "notifications": {"on_significant": True},
        "tags": ["active", "endpoints", "builtin"],
    })

    defs.append({
        "key": BUILTIN_TECHNOLOGY_REFRESH,
        "builtin_key": BUILTIN_TECHNOLOGY_REFRESH,
        "name": "Technology Refresh",
        "description": ("Re-run the Module 3 fingerprinting process for monitored assets; "
                        "changes flow to Module 4 through the technology event stream."),
        "version": "1.0.0",
        "enabled": True,
        "trigger": TRIGGER_MANUAL,
        "target_selection": {"policy": "program_in_scope"},
        "steps": [
            {"id": "load_scope", "type": "load_scope", "name": "Load program scope"},
            {"id": "load_assets", "type": "load_assets", "name": "Load monitored assets",
             "depends_on": ["load_scope"]},
            {"id": "technology_enrich", "type": "technology_enrich",
             "name": "Run Module 3 fingerprinting", "depends_on": ["load_assets"],
             "config": {"max_assets": 50}, "timeout_seconds": 900},
            {"id": "publish_events", "type": "publish_events", "name": "Publish workflow summary",
             "depends_on": ["technology_enrich"], "optional": True},
            {"id": "notify", "type": "notify", "name": "Notify on technology changes",
             "depends_on": ["technology_enrich"], "optional": True},
        ],
        "execution_policy": {"max_targets_per_execution": 50},
        "notifications": {"on_significant": True},
        "tags": ["active", "technology", "builtin"],
    })

    defs.append({
        "key": BUILTIN_SAFE_SECURITY_CHECKS,
        "builtin_key": BUILTIN_SAFE_SECURITY_CHECKS,
        "name": "Safe Security Checks",
        "description": ("Execute approved, versioned safe checks against explicitly "
                        "authorized assets. DISABLED by default: requires an explicit "
                        "enable plus execution_policies.nuclei_enabled=true and a "
                        "permitted template allowlist. Never runs intrusive, "
                        "denial-of-service, brute-force or state-changing templates."),
        "version": "1.0.0",
        "enabled": False,
        "trigger": TRIGGER_MANUAL,
        "target_selection": {"policy": "program_in_scope"},
        "steps": [
            {"id": "load_scope", "type": "load_scope", "name": "Load program scope"},
            {"id": "load_assets", "type": "load_assets", "name": "Load explicitly authorized assets",
             "depends_on": ["load_scope"]},
            {"id": "safe_checks", "type": "safe_checks", "name": "Execute approved safe checks",
             "depends_on": ["load_assets"],
             "config": {"tool": "nuclei", "template_ids": []},
             "timeout_seconds": 1200},
            {"id": "normalize", "type": "normalize", "name": "Normalize results",
             "depends_on": ["safe_checks"]},
            {"id": "deduplicate", "type": "deduplicate", "name": "Deduplicate findings",
             "depends_on": ["normalize"]},
            {"id": "publish_events", "type": "publish_events", "name": "Publish findings for correlation",
             "depends_on": ["deduplicate"]},
            {"id": "notify", "type": "notify", "name": "Notify on findings",
             "depends_on": ["publish_events"], "optional": True},
        ],
        "execution_policy": {"max_targets_per_execution": 25},
        "notifications": {"on_significant": True},
        "tags": ["active", "safe-checks", "builtin", "disabled-by-default"],
    })

    return defs


def seed_builtin_workflows(db) -> int:
    """Insert missing built-ins; never overwrite operator changes. Returns count inserted."""
    now = utcnow()
    inserted = 0
    for definition in builtin_definitions():
        existing = db[WORKFLOW_DEFINITIONS].find_one({"builtin_key": definition["builtin_key"]})
        if existing is not None:
            continue
        db[WORKFLOW_DEFINITIONS].insert_one({
            **definition,
            "schema_version": 1,
            "created_at": now,
            "updated_at": now,
            "created_by": "system",
        })
        inserted += 1
    return inserted
