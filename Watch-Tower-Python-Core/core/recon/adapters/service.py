"""DNS, HTTP, endpoint-discovery and approved-check adapters.

``dnsx``/``httpx``/``katana``/``nuclei`` are optional binaries. The DNS
and HTTP steps additionally have internal implementations (dnspython /
requests) in the step executor used when the binary is absent.
"""

from __future__ import annotations

import json
import logging
import re

from core.recon import target_validator
from core.recon.adapters.base import ToolAdapter, STATUS_DENIED, AdapterResult

log = logging.getLogger(__name__)

_JSON_LINE = re.compile(r"\{.*\}")


class DnsxAdapter(ToolAdapter):
    name = "dnsx"
    operation_type = "active"
    binary = "dnsx"
    default_timeout = 120

    def build_command(self, inputs, config):
        targets = [t for t in (inputs.get("targets") or []) if t]
        if not targets:
            raise ValueError("at least one target is required")
        stdin_data = ("\n".join(targets) + "\n").encode("utf-8")
        return [self.binary, "-silent", "-resp", "-json"], stdin_data

    def parse_output(self, output: bytes):
        records, errors = [], []
        for line in output.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                match = _JSON_LINE.search(line)
                if not match:
                    continue
                try:
                    row = json.loads(match.group(0))
                except ValueError:
                    errors.append(f"unparseable dnsx line: {line[:120]}")
                    continue
            if not isinstance(row, dict):
                continue
            record_types = row.get("a") or row.get("aaaa") or []
            host = row.get("host") or row.get("input")
            for ip in (record_types if isinstance(record_types, list) else [record_types]):
                records.append({"hostname": host, "record_type": "A", "value": str(ip),
                                "type": "dns_record", "source": "dnsx"})
            if row.get("cname"):
                values = row["cname"] if isinstance(row["cname"], list) else [row["cname"]]
                for cname in values:
                    records.append({"hostname": host, "record_type": "CNAME", "value": str(cname),
                                    "type": "dns_record", "source": "dnsx"})
        return records, errors


class HttpxAdapter(ToolAdapter):
    name = "httpx"
    operation_type = "active"
    binary = "httpx"
    default_timeout = 120

    def build_command(self, inputs, config):
        targets = [t for t in (inputs.get("targets") or []) if t]
        if not targets:
            raise ValueError("at least one target is required")
        stdin_data = ("\n".join(targets) + "\n").encode("utf-8")
        timeout = int(config.get("timeout_seconds", 10))
        argv = [self.binary, "-silent", "-json", "-status-code", "-title",
                "-tech-detect", "-follow-redirects=false", "-timeout", str(timeout)]
        return argv, stdin_data

    def parse_output(self, output: bytes):
        records, errors = [], []
        for line in output.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                errors.append(f"unparseable httpx line: {line[:120]}")
                continue
            if not isinstance(row, dict):
                continue
            tech = row.get("tech") or row.get("technologies") or []
            records.append({
                "url": row.get("url") or row.get("input"),
                "host": row.get("host") or row.get("input"),
                "status_code": row.get("status_code") or row.get("status-code"),
                "title": row.get("title"),
                "content_length": row.get("content_length"),
                "technologies": list(tech) if isinstance(tech, list) else [str(tech)],
                "webserver": row.get("webserver"),
                "type": "http_service",
                "source": "httpx",
            })
        return records, errors


class KatanaAdapter(ToolAdapter):
    name = "katana"
    operation_type = "active"
    binary = "katana"
    default_timeout = 240

    def build_command(self, inputs, config):
        url = (inputs.get("url") or "").strip()
        if not url:
            raise ValueError("a url is required")
        depth = int(config.get("depth", 2))
        depth = max(1, min(depth, 3))  # bounded by construction
        limit = int(config.get("max_response", 100))
        limit = max(1, min(limit, 500))
        return [self.binary, "-silent", "-u", url, "-d", str(depth),
                "-ct", str(limit), "-jc"], None

    def parse_output(self, output: bytes):
        records = []
        seen = set()
        for line in output.decode("utf-8", "replace").splitlines():
            url = line.strip()
            if not url.startswith(("http://", "https://")):
                continue
            parsed = target_validator.split_url(url)
            if not parsed:
                continue
            key = f"{parsed['host']}{parsed['path']}"
            if key in seen:
                continue
            seen.add(key)
            records.append({"url": f"{parsed['scheme']}://{parsed['host']}{parsed['path']}",
                            "host": parsed["host"], "type": "endpoint", "source": "katana"})
        return records, []


# Versioned, reviewed allowlist of safe Nuclei templates. Anything not
# listed here can never be executed by this module, regardless of policy.
NUCLEI_APPROVED_TEMPLATES: dict[str, dict] = {
    "tech-detect": {"category": "tech", "severity": "info",
                    "description": "technology fingerprinting via passive matchers"},
    "http-missing-security-headers": {"category": "misconfig", "severity": "info",
                                      "description": "missing security headers (informational)"},
    "exposed-git-config": {"category": "info-disclosure", "severity": "low",
                           "description": "exposure of a .git/config file (read-only)"},
    "exposed-env-file": {"category": "info-disclosure", "severity": "low",
                         "description": "exposure of a .env file (read-only)"},
    "tls-version-deprecated": {"category": "misconfig", "severity": "low",
                               "description": "deprecated TLS versions offered"},
}


class NucleiAdapter(ToolAdapter):
    """Approved safe checks only. Disabled unless the policy explicitly
    enables nuclei and permits the specific template IDs."""

    name = "nuclei"
    operation_type = "active"
    binary = "nuclei"
    default_timeout = 300

    def build_command(self, inputs, config):
        url = (inputs.get("url") or "").strip()
        if not url:
            raise ValueError("a url is required")
        template_ids = [t for t in (config.get("template_ids") or [])
                        if t in NUCLEI_APPROVED_TEMPLATES]
        if not template_ids:
            raise ValueError("no approved template ids were provided")
        argv = [self.binary, "-silent", "-json", "-u", url,
                "-id", ",".join(template_ids)]
        return argv, None

    def parse_output(self, output: bytes):
        records, errors = [], []
        for line in output.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                errors.append(f"unparseable nuclei line: {line[:160]}")
                continue
            info = (row or {}).get("info") or {}
            template_id = row.get("template-id") or info.get("id") or row.get("templateID")
            records.append({
                "id": template_id,
                "url": row.get("matched-at") or row.get("host") or (row.get("url") or ""),
                "name": info.get("name"),
                "severity": info.get("severity"),
                "type": "safe_check_finding",
                "source": "nuclei",
            })
        return records, errors

    def run(self, inputs, *, config=None, policy=None, timeout=None,
            cancel_check=None, on_pid=None, max_targets=None) -> AdapterResult:
        """Fail closed unless the policy explicitly permits every requested template."""
        from core.recon import policy_engine

        config = config or {}
        policy = policy or {}
        requested = [t for t in (config.get("template_ids") or []) if t]
        if not requested:
            return AdapterResult(self.name, status=STATUS_DENIED,
                                 errors=["no template ids configured"])
        for template_id in requested:
            if template_id not in NUCLEI_APPROVED_TEMPLATES:
                return AdapterResult(self.name, status=STATUS_DENIED,
                                     errors=[f"template {template_id!r} is not on the reviewed allowlist"])
            ok, reason = policy_engine.nuclei_decision(
                policy, template_id, NUCLEI_APPROVED_TEMPLATES[template_id]["category"])
            if not ok:
                return AdapterResult(self.name, status=STATUS_DENIED, errors=[reason])
        return super().run(inputs, config=config, policy=policy, timeout=timeout,
                           cancel_check=cancel_check, on_pid=on_pid, max_targets=max_targets)
