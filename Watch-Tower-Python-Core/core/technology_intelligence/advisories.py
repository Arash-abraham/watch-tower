"""Advisory & exposure intelligence — conservative by construction.

Labels are *signals for manual review*, never vulnerability claims:

``ADVISORY_MATCH``       exact observed version provably inside an
                         advisory's affected range
``POSSIBLE_EXPOSURE``    accompanies ADVISORY_MATCH / family matches
``OUTDATED_TECHNOLOGY``  observed version older than latest known
``END_OF_LIFE``          observed family past its published EOL date
``NEEDS_MANUAL_REVIEW``  advisories exist but the version is unknown
                         or not provably comparable

The engine never performs exploitation or validation beyond version
comparison, and every advisory record keeps its source URL and fetch
timestamp so freshness is visible.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from core.technology_intelligence import versions
from core.technology_intelligence.models import (
    LABEL_ADVISORY_MATCH, LABEL_END_OF_LIFE, LABEL_NEEDS_REVIEW, LABEL_OUTDATED,
    LABEL_POSSIBLE_EXPOSURE, OBS_ACTIVE, VERSION_EXACT, VERSION_FAMILY, utcnow,
)
from core.technology_intelligence.store import TECHNOLOGY_ADVISORIES, TECHNOLOGY_OBSERVATIONS

log = logging.getLogger(__name__)

EOL_PATH = Path(__file__).resolve().parent / "data" / "technology_eol.json"

# Conservative, explicit technology -> package mappings. Only mapped
# technologies are queried against OSV/GHSA — guessing package names
# would produce noise, not intelligence.
OSV_PACKAGES = {
    "jquery": {"ecosystem": "npm", "name": "jquery"},
    "lodash": {"ecosystem": "npm", "name": "lodash"},
    "bootstrap": {"ecosystem": "npm", "name": "bootstrap"},
    "django": {"ecosystem": "PyPI", "name": "django"},
    "laravel": {"ecosystem": "Packagist", "name": "laravel/framework"},
    "ruby on rails": {"ecosystem": "RubyGems", "name": "rails"},
    "express": {"ecosystem": "npm", "name": "express"},
    "next.js": {"ecosystem": "npm", "name": "next"},
    "wordpress": {"ecosystem": "Packagist", "name": "wordpress/core"},
}


class AdvisorySourceError(Exception):
    """Advisory source failure with an operator-safe reason."""


def _https_json(url: str, *, method: str = "GET", payload: dict | None = None,
                timeout: int = 15, headers: dict | None = None):
    import requests
    response = requests.request(method, url, json=payload, timeout=timeout,
                                headers={"User-Agent": "WatchTower-TechIntel/1.0",
                                         **(headers or {})})
    response.raise_for_status()
    return response.json()


class OsvAdvisorySource:
    """OSV.dev query API (https://api.osv.dev/v1/query)."""

    name = "osv"
    base_url = "https://api.osv.dev/v1/query"

    def __init__(self, fetcher=None):
        self.fetcher = fetcher

    def fetch(self, technology: str) -> list[dict]:
        mapping = OSV_PACKAGES.get(technology.lower())
        if not mapping:
            return []
        payload = {"package": {"ecosystem": mapping["ecosystem"], "name": mapping["name"]}}
        try:
            data = (self.fetcher or (lambda p: _https_json(self.base_url, method="POST",
                                                           payload=p)))(payload)
        except Exception as exc:
            raise AdvisorySourceError(f"osv query failed for {technology}: {exc}") from exc
        advisories = []
        for vuln in (data or {}).get("vulns", []):
            affected = []
            for aff in vuln.get("affected", []):
                for rng in aff.get("ranges", []):
                    introduced = fixed = None
                    for event in rng.get("events", []):
                        introduced = event.get("introduced", introduced)
                        fixed = event.get("fixed", fixed)
                    affected.append({"introduced": introduced, "fixed": fixed})
            advisories.append({
                "source": self.name,
                "advisory_id": vuln.get("id"),
                "technology": technology.lower(),
                "summary": (vuln.get("summary") or vuln.get("details") or "")[:500],
                "severity": (vuln.get("database_specific") or {}).get("severity"),
                "affected": affected,
                "url": f"https://osv.dev/vulnerability/{vuln.get('id')}",
                "published_at": vuln.get("published"),
            })
        return advisories


class GhsaAdvisorySource:
    """GitHub Security Advisories (https://api.github.com/advisories)."""

    name = "ghsa"
    base_url = "https://api.github.com/advisories"

    def __init__(self, fetcher=None):
        self.fetcher = fetcher

    def fetch(self, technology: str) -> list[dict]:
        mapping = OSV_PACKAGES.get(technology.lower())
        if not mapping:
            return []
        url = (f"{self.base_url}?ecosystem={mapping['ecosystem'].lower()}"
               f"&affects={mapping['name']}&per_page=50")
        try:
            data = (self.fetcher or (lambda u: _https_json(u)))(url)
        except Exception as exc:
            raise AdvisorySourceError(f"ghsa query failed for {technology}: {exc}") from exc
        advisories = []
        for item in data or []:
            affected = []
            for vuln in item.get("vulnerabilities", []):
                rng = vuln.get("vulnerable_version_range") or ""
                affected.append({"raw_range": rng, "introduced": None,
                                 "fixed": vuln.get("first_patched_version")})
            advisories.append({
                "source": self.name,
                "advisory_id": item.get("ghsa_id"),
                "technology": technology.lower(),
                "summary": (item.get("summary") or "")[:500],
                "severity": item.get("severity"),
                "affected": affected,
                "url": item.get("html_url"),
                "published_at": item.get("published_at"),
            })
        return advisories


class NvdAdvisorySource:
    """NVD CVE API (https://services.nvd.nist.gov/rest/json/cves/2.0).

    Disabled unless explicitly listed in the configured sources; NVD
    keyword search is noisy, so results always require manual review.
    """

    name = "nvd"
    base_url = "https://services.nvd.nist.gov/rest/json/cves/2.0"

    def __init__(self, fetcher=None):
        self.fetcher = fetcher

    def fetch(self, technology: str) -> list[dict]:
        url = f"{self.base_url}?keywordSearch={technology}&resultsPerPage=20"
        try:
            data = (self.fetcher or (lambda u: _https_json(u)))(url)
        except Exception as exc:
            raise AdvisorySourceError(f"nvd query failed for {technology}: {exc}") from exc
        advisories = []
        for item in (data or {}).get("vulnerabilities", []):
            cve = item.get("cve") or {}
            descriptions = cve.get("descriptions") or []
            summary = next((d.get("value") for d in descriptions
                            if d.get("lang") == "en"), "")
            advisories.append({
                "source": self.name,
                "advisory_id": cve.get("id"),
                "technology": technology.lower(),
                "summary": (summary or "")[:500],
                "severity": None,
                "affected": [],  # keyword match only -> always manual review
                "url": f"https://nvd.nist.gov/vuln/detail/{cve.get('id')}",
                "published_at": cve.get("published"),
            })
        return advisories


SOURCES = {"osv": OsvAdvisorySource, "ghsa": GhsaAdvisorySource, "nvd": NvdAdvisorySource}


def load_eol_data(path: Path | None = None) -> dict:
    try:
        payload = json.loads(Path(path or EOL_PATH).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:  # pragma: no cover
        log.warning("cannot load EOL data: %s", exc)
        return {}
    return {k: v for k, v in payload.items() if not k.startswith("_")}


def store_advisories(db, advisories: list[dict], *, now=None) -> int:
    now = now or utcnow()
    count = 0
    for adv in advisories:
        if not adv.get("advisory_id"):
            continue
        db[TECHNOLOGY_ADVISORIES].update_one(
            {"source": adv["source"], "advisory_id": adv["advisory_id"],
             "technology": adv["technology"]},
            {"$set": {**adv, "fetched_at": now},
             "$setOnInsert": {"created_at": now}},
            upsert=True)
        count += 1
    return count


def refresh(db, *, technologies: list[str] | None = None,
            sources: list[str] | None = None, fetchers: dict | None = None,
            now=None) -> dict:
    """Refresh advisory reference data for observed technologies."""
    now = now or utcnow()
    if technologies is None:
        technologies = sorted({doc["technology"] for doc in
                               db[TECHNOLOGY_OBSERVATIONS].find({}, {"technology": 1})})
    summary = {"fetched": 0, "errors": []}
    for source_name in (sources or ["osv", "ghsa"]):
        source_cls = SOURCES.get(source_name)
        if source_cls is None:
            summary["errors"].append(f"unknown advisory source {source_name!r}")
            continue
        source = source_cls(fetcher=(fetchers or {}).get(source_name))
        for technology in technologies:
            try:
                summary["fetched"] += store_advisories(db, source.fetch(technology), now=now)
            except AdvisorySourceError as exc:
                summary["errors"].append(str(exc))
    return summary


def evaluate_observation(db, observation: dict, *, eol_data: dict | None = None,
                         now=None) -> dict:
    """Compute conservative exposure labels for one observation."""
    now = now or utcnow()
    technology = observation.get("technology") or ""
    version = observation.get("version")
    precision = observation.get("version_precision") or "UNKNOWN"
    labels: set[str] = set()
    matches: list[dict] = []
    notes: list[str] = []

    advisory_docs = list(db[TECHNOLOGY_ADVISORIES].find({"technology": technology}).limit(200))
    for adv in advisory_docs:
        matched = None
        for rng in adv.get("affected") or []:
            if rng.get("introduced") is None and rng.get("fixed") is None:
                continue
            result = versions.in_range(version, rng.get("introduced"), rng.get("fixed"))
            if result is True:
                matched = True
                break
            if result is None:
                matched = matched or None
        if matched is True and precision == VERSION_EXACT:
            labels.update({LABEL_ADVISORY_MATCH, LABEL_POSSIBLE_EXPOSURE})
            matches.append({"source": adv["source"], "advisory_id": adv["advisory_id"],
                            "url": adv.get("url"), "fetched_at": adv.get("fetched_at"),
                            "match": "version in affected range"})
        elif matched is True and precision == VERSION_FAMILY:
            labels.update({LABEL_POSSIBLE_EXPOSURE, LABEL_NEEDS_REVIEW})
            matches.append({"source": adv["source"], "advisory_id": adv["advisory_id"],
                            "url": adv.get("url"), "fetched_at": adv.get("fetched_at"),
                            "match": "family version in affected range (imprecise)"})
        elif matched is None or version is None:
            labels.add(LABEL_NEEDS_REVIEW)
            matches.append({"source": adv["source"], "advisory_id": adv["advisory_id"],
                            "url": adv.get("url"), "fetched_at": adv.get("fetched_at"),
                            "match": "advisory exists; version not provably comparable"})
    if advisory_docs and version is None:
        notes.append("version unknown — advisories cannot be matched, manual review needed")

    eol_data = eol_data if eol_data is not None else load_eol_data()
    reference = eol_data.get(technology)
    if reference and version:
        latest = reference.get("latest_known")
        if latest and versions.compare(version, latest) == -1 and not versions.same_family(
                version, latest):
            labels.add(LABEL_OUTDATED)
            notes.append(f"observed {version} is older than latest known {latest} "
                         f"(reference: {reference.get('source_url')})")
        for entry in reference.get("eol") or []:
            if versions.same_family(version, entry["family"],
                                    depth=entry["family"].count(".") + 1):
                try:
                    eol_date = datetime.fromisoformat(entry["eol_date"]).replace(
                        tzinfo=timezone.utc)
                except ValueError:
                    continue
                if eol_date <= now:
                    labels.add(LABEL_END_OF_LIFE)
                    notes.append(f"family {entry['family']} reached end of life "
                                 f"{entry['eol_date']} (reference: {reference.get('source_url')})")

    exposure = {
        "labels": sorted(labels),
        "matches": matches[:50],
        "notes": notes,
        "disclaimer": ("advisory matches are review signals based on conservative version "
                       "comparison — they are NOT confirmed vulnerabilities and nothing "
                       "was exploited or validated"),
        "evaluated_at": now,
    }
    db[TECHNOLOGY_OBSERVATIONS].update_one(
        {"_id": observation["_id"]}, {"$set": {"exposure": exposure}})
    return exposure


def recompute_exposure(db, *, now=None) -> dict:
    """Evaluate exposure for all active observations."""
    now = now or utcnow()
    eol_data = load_eol_data()
    summary = {"evaluated": 0, "labeled": 0}
    for observation in db[TECHNOLOGY_OBSERVATIONS].find({"status": OBS_ACTIVE}):
        exposure = evaluate_observation(db, observation, eol_data=eol_data, now=now)
        summary["evaluated"] += 1
        if exposure["labels"]:
            summary["labeled"] += 1
    return summary
