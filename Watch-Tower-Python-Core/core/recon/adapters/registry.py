"""Central registry of tool adapters + health snapshots in Mongo."""

from __future__ import annotations

import logging

from core.diff import utcnow
from core.recon.adapters import discovery, service
from core.recon.adapters.base import ToolAdapter
from core.recon.store import RECON_TOOL_REGISTRY

log = logging.getLogger(__name__)


def default_adapters() -> dict[str, ToolAdapter]:
    adapters = [
        discovery.SubfinderAdapter(),
        discovery.AmassAdapter(),
        discovery.FindomainAdapter(),
        discovery.CrtShAdapter(),
        discovery.GauAdapter(),
        discovery.WaybackurlsAdapter(),
        service.DnsxAdapter(),
        service.HttpxAdapter(),
        service.KatanaAdapter(),
        service.NucleiAdapter(),
    ]
    return {adapter.name: adapter for adapter in adapters}


def adapter_statuses(registry: dict[str, ToolAdapter] | None = None) -> list[dict]:
    registry = registry or default_adapters()
    statuses = []
    for name in sorted(registry):
        adapter = registry[name]
        status = adapter.check_available()
        status["operation_type"] = adapter.operation_type
        status["internal"] = adapter.is_internal()
        statuses.append(status)
    return statuses


def health_check(db, registry: dict[str, ToolAdapter] | None = None, *, now=None) -> list[dict]:
    """Probe every adapter and persist the snapshot into recon_tool_registry."""
    now = now or utcnow()
    statuses = adapter_statuses(registry)
    for status in statuses:
        db[RECON_TOOL_REGISTRY].update_one(
            {"tool": status["tool"]},
            {"$set": {**status, "last_health_check": now},
             "$setOnInsert": {"first_health_check": now}},
            upsert=True,
        )
    return statuses


def configured_warnings(registry: dict[str, ToolAdapter] | None = None) -> list[str]:
    warnings = []
    for status in adapter_statuses(registry):
        if not status["installed"]:
            warnings.append(f"{status['tool']}: {status['detail']}")
        elif not status.get("version") and not status.get("internal"):
            warnings.append(f"{status['tool']}: installed but version could not be detected")
    return warnings
