"""Passive subdomain / URL discovery adapters.

External binaries are optional; when missing the adapter reports
UNAVAILABLE and the workflow step decides whether that is fatal.
``crtsh`` is internal (uses the existing Module 01 collector) and
always available.
"""

from __future__ import annotations

import json
import logging

from core.recon import target_validator
from core.recon.adapters.base import (
    STATUS_SUCCESS, AdapterResult, ToolAdapter, redact,
)
from core.asset_intelligence import normalizer

log = logging.getLogger(__name__)


def _root_domain(value: str) -> str | None:
    return normalizer.normalize_hostname(value, allow_wildcard=False)


def _hostname_records(lines) -> list[dict]:
    records = []
    for line in lines:
        host = normalizer.normalize_hostname(line, allow_url=False)
        if host:
            records.append({"hostname": host, "type": "subdomain", "source": "tool"})
    return records


class SubfinderAdapter(ToolAdapter):
    name = "subfinder"
    operation_type = "passive"
    binary = "subfinder"
    default_timeout = 300

    def build_command(self, inputs, config):
        domain = _root_domain(inputs.get("domain", ""))
        if not domain:
            raise ValueError("a valid domain is required")
        return [self.binary, "-silent", "-oJ", "-d", domain], None

    def parse_output(self, output: bytes):
        records, errors = [], []
        for line in output.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if not line:
                continue
            host = None
            try:
                row = json.loads(line)
                host = (row or {}).get("host") if isinstance(row, dict) else None
            except ValueError:
                host = line  # tolerate plain-line output across versions
            host = normalizer.normalize_hostname(host or "", allow_url=False)
            if host:
                records.append({"hostname": host, "type": "subdomain", "source": "subfinder"})
        return records, errors


class AmassAdapter(ToolAdapter):
    name = "amass"
    operation_type = "passive"
    binary = "amass"
    default_timeout = 300
    version_args = ("-version",)

    def build_command(self, inputs, config):
        domain = _root_domain(inputs.get("domain", ""))
        if not domain:
            raise ValueError("a valid domain is required")
        return [self.binary, "enum", "-passive", "-silent", "-d", domain], None

    def parse_output(self, output: bytes):
        records, errors = [], []
        for line in output.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if not line or line.startswith(("INFO", "WARN", "ERRO")):
                continue
            host = normalizer.normalize_hostname(line, allow_url=False)
            if host:
                records.append({"hostname": host, "type": "subdomain", "source": "amass"})
        return records, errors


class FindomainAdapter(ToolAdapter):
    name = "findomain"
    operation_type = "passive"
    binary = "findomain"
    default_timeout = 120

    def build_command(self, inputs, config):
        domain = _root_domain(inputs.get("domain", ""))
        if not domain:
            raise ValueError("a valid domain is required")
        return [self.binary, "-q", "-t", domain], None

    def parse_output(self, output: bytes):
        return _hostname_records(output.decode("utf-8", "replace").splitlines()), []


class CrtShAdapter(ToolAdapter):
    """Internal passive adapter backed by Module 01's crt.sh collector."""

    name = "crtsh"
    operation_type = "passive"
    binary = ""
    default_timeout = 60

    def build_command(self, inputs, config):
        domain = _root_domain((inputs or {}).get("domain", ""))
        if not domain:
            raise ValueError("a valid domain is required")
        return ["internal:crtsh", domain], None

    def parse_output(self, output: bytes):
        return [], []

    def run(self, inputs, *, config=None, policy=None, timeout=None,
            cancel_check=None, on_pid=None, max_targets=None) -> AdapterResult:
        import time

        started = time.monotonic()
        domain = _root_domain((inputs or {}).get("domain", ""))
        if not domain:
            return AdapterResult(self.name, status="DENIED", errors=["a valid domain is required"])
        if cancel_check is not None and cancel_check():
            return AdapterResult(self.name, status="CANCELLED", errors=["execution cancelled"])
        from core.discovery import _crtsh  # Module 01's streaming crt.sh reader

        try:
            rows = _crtsh(domain, timeout=int(timeout or config.get("timeout_seconds", 45)) if config else int(timeout or 45))
        except Exception as exc:  # noqa: BLE001
            return AdapterResult(self.name, status="ERROR", errors=[redact(str(exc))[:300]])
        limit = max_targets or 10000
        records = []
        for name, _sources in rows:
            host = normalizer.normalize_hostname(name, allow_url=False)
            if host and (host == domain or host.endswith("." + domain)):
                records.append({"hostname": host, "type": "subdomain", "source": "crtsh"})
            if len(records) >= limit:
                break
        duration_ms = int((time.monotonic() - started) * 1000)
        return AdapterResult(self.name, status=STATUS_SUCCESS, records=records,
                             duration_ms=duration_ms)


def _url_records(lines, source: str) -> list[dict]:
    records = []
    seen = set()
    for line in lines:
        url = (line or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        parsed = target_validator.split_url(url)
        if not parsed:
            continue
        key = f"{parsed['host']}{parsed['path']}"
        if key in seen:
            continue
        seen.add(key)
        records.append({
            "url": f"{parsed['scheme']}://{parsed['host']}{parsed['path']}",
            "host": parsed["host"],
            "type": "url",
            "source": source,
        })
    return records


class GauAdapter(ToolAdapter):
    name = "gau"
    operation_type = "passive"
    binary = "gau"
    default_timeout = 180
    version_args = ("--version",)

    def build_command(self, inputs, config):
        domain = _root_domain(inputs.get("domain", ""))
        if not domain:
            raise ValueError("a valid domain is required")
        return [self.binary, domain], None

    def parse_output(self, output: bytes):
        return _url_records(output.decode("utf-8", "replace").splitlines(), "gau"), []


class WaybackurlsAdapter(ToolAdapter):
    name = "waybackurls"
    operation_type = "passive"
    binary = "waybackurls"
    default_timeout = 180
    version_args = ("--version",)

    def build_command(self, inputs, config):
        domain = _root_domain(inputs.get("domain", ""))
        if not domain:
            raise ValueError("a valid domain is required")
        return [self.binary], f"{domain}\n".encode("utf-8")

    def parse_output(self, output: bytes):
        return _url_records(output.decode("utf-8", "replace").splitlines(), "waybackurls"), []
