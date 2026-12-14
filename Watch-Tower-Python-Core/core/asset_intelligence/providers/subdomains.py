"""Passive subdomain discovery providers.

Wraps the existing, battle-tested collectors in
:mod:`core.discovery` / :mod:`core.discovery_sources` so the new
engine reuses them instead of duplicating logic. Subfinder, Amass
(passive) and Findomain are optional local binaries: when a binary
is missing the provider reports ``unavailable`` instead of failing
the whole job.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess

from core.asset_intelligence import normalizer
from core.asset_intelligence.models import Observation
from core.asset_intelligence.providers.base import DiscoveryProvider, ProviderError
from core.discovery_sources import lookup

log = logging.getLogger(__name__)


class _BinaryProvider(DiscoveryProvider):
    binary: str = ""
    passive_args: tuple[str, ...] = ()

    def validate_configuration(self) -> None:
        if not shutil.which(self.binary):
            raise ProviderError(f"{self.binary} binary not found on PATH")

    def discover(self, target: str, context: dict) -> list[Observation]:
        root = normalizer.normalize_hostname(target)
        if not root:
            raise ProviderError("invalid target")
        try:
            result = subprocess.run(
                [self.binary, *self.passive_args, root],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=self.timeout, check=True,
            )
        except subprocess.TimeoutExpired as exc:
            raise ProviderError("timed out") from exc
        except subprocess.CalledProcessError as exc:
            raise ProviderError(f"exited with code {exc.returncode}") from exc
        except OSError as exc:
            raise ProviderError("could not start binary") from exc
        observations: list[Observation] = []
        for line in result.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            host = line
            try:
                row = json.loads(line)
                if isinstance(row, dict) and isinstance(row.get("host"), str):
                    host = row["host"]
            except ValueError:
                pass
            normalized = normalizer.normalize_hostname(host, allow_url=False)
            if normalized and normalized.endswith("." + root):
                observations.append(Observation(provider=self.name, asset_type="SUBDOMAIN",
                                                value=normalized, confidence=0.9,
                                                metadata={"root": root}))
        return observations


class SubfinderProvider(_BinaryProvider):
    name = "subfinder"
    binary = "subfinder"
    passive_args = ("-silent", "-oJ", "-cs")
    timeout = 300


class AmassProvider(_BinaryProvider):
    """Amass in passive mode only (``-passive``). Never active."""

    name = "amass"
    binary = "amass"
    passive_args = ("enum", "-passive", "-silent", "-d")
    timeout = 300


class FindomainProvider(_BinaryProvider):
    name = "findomain"
    binary = "findomain"
    passive_args = ("-q",)
    timeout = 300


class CertificateTransparencyProvider(DiscoveryProvider):
    """crt.sh subdomain observations (names only; full cert data lives
    in :mod:`core.asset_intelligence.providers.certificates`)."""

    name = "crtsh"
    timeout = 45

    def discover(self, target: str, context: dict) -> list[Observation]:
        root = normalizer.normalize_hostname(target)
        if not root:
            raise ProviderError("invalid target")
        # Reuse the shared crt.sh reader in core.discovery (streaming,
        # size-capped, never contacts the discovered hosts).
        from core.discovery import _crtsh

        try:
            rows = _crtsh(root, timeout=self.timeout)
        except Exception as exc:  # noqa: BLE001
            raise ProviderError(str(exc)) from exc
        names = {value for value, _sources in rows}
        observations = []
        for name in sorted(names):
            normalized = normalizer.normalize_hostname(name, allow_url=False)
            if normalized and normalized.endswith("." + root):
                observations.append(Observation(provider=self.name, asset_type="SUBDOMAIN",
                                                value=normalized, confidence=0.9,
                                                metadata={"root": root}))
        return observations


class ThirdPartyIndexProvider(DiscoveryProvider):
    """Adapter for credentialed third-party indexes (SecurityTrails,
    DNSDB, urlscan, Chaos, Cert Spotter, VirusTotal, Common Crawl).

    Reuses :func:`core.discovery_sources.lookup` so pagination,
    budgets and error handling stay identical to the legacy path.
    """

    def __init__(self, provider_id: str, timeout: int = 45):
        self.name = provider_id
        self.timeout = timeout

    def validate_configuration(self) -> None:
        from core.discovery_sources import PROVIDER_KEYS, provider_key

        if self.name in PROVIDER_KEYS and not provider_key(self.name):
            raise ProviderError(f"{self.name} requires {PROVIDER_KEYS[self.name]}")

    def discover(self, target: str, context: dict) -> list[Observation]:
        root = normalizer.normalize_hostname(target)
        if not root:
            raise ProviderError("invalid target")
        self.validate_configuration()
        try:
            outcome = lookup(self.name, root, timeout=self.timeout)
        except Exception as exc:  # noqa: BLE001 — adapter errors become provider errors
            raise ProviderError(str(exc)) from exc
        if outcome.error:
            raise ProviderError(outcome.error)
        observations = []
        for name in sorted(outcome.names):
            normalized = normalizer.normalize_hostname(name, allow_url=False)
            if normalized and normalized.endswith("." + root):
                observations.append(Observation(provider=self.name, asset_type="SUBDOMAIN",
                                                value=normalized, confidence=0.85,
                                                metadata={"root": root, "limited": outcome.limited}))
        return observations
