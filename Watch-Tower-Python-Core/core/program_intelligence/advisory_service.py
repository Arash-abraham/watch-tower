"""Public advisory intelligence — NVD, CISA KEV, vendor references.

Principles:

* Official feeds only, retrieved over HTTPS from hard-coded hosts (SSRF-safe).
* Every record carries provenance (source, URL, retrieved_at) and the
  collection timestamp of the underlying program/asset/technology context.
* CVE identifiers are normalized and deduplicated.
* Applicability is ALWAYS qualified: POTENTIALLY_RELEVANT /
  APPLICABILITY_UNVERIFIED / APPLICABILITY_CONFIRMED_BY_EVIDENCE /
  NOT_APPLICABLE. Exploitability is never claimed without evidence —
  CISA KEV listing is recorded as a feed fact, not as proof an asset is
  exploitable.
* All failures are surfaced; a failed source never corrupts stored data.
"""

from __future__ import annotations

import logging
import re

from core.diff import utcnow
from core.program_intelligence.evidence_manager import sanitize_text
from core.program_intelligence.models import (
    ADVISORY_CONFIRMED, ADVISORY_NOT_APPLICABLE, ADVISORY_POTENTIALLY_RELEVANT,
    ADVISORY_UNVERIFIED, ADVISORIES,
)
from core.technology_intelligence import versions
from core.technology_intelligence.store import TECHNOLOGY_OBSERVATIONS

log = logging.getLogger(__name__)

CISA_KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
NVD_API_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
USER_AGENT = "WatchTower-ProgramIntel/1.0"
REQUEST_TIMEOUT = 20
MAX_RESULTS = 1000

_CVE_RE = re.compile(r"^CVE-\d{4}-\d{4,}$", re.IGNORECASE)

# Conservative, explicit technology <-> advisory-product aliases. Only
# exact (lowercased) matches are used — never substring heuristics.
PRODUCT_ALIASES = {
    "jquery": ["jquery"],
    "lodash": ["lodash"],
    "bootstrap": ["bootstrap"],
    "django": ["django"],
    "laravel": ["laravel", "laravel/framework"],
    "ruby on rails": ["rails"],
    "express": ["express"],
    "next.js": ["next.js"],
    "wordpress": ["wordpress"],
    "nginx": ["nginx"],
    "apache": ["apache http server", "http_server", "apache"],
    "drupal": ["drupal"],
    "gitlab": ["gitlab"],
    "grafana": ["grafana"],
    "jenkins": ["jenkins"],
}

APPLICABILITY_STATUSES = (ADVISORY_POTENTIALLY_RELEVANT, ADVISORY_UNVERIFIED,
                          ADVISORY_CONFIRMED, ADVISORY_NOT_APPLICABLE)


class AdvisorySourceError(RuntimeError):
    """Operator-safe advisory source failure."""


def normalize_cve(value) -> str | None:
    if not value:
        return None
    value = str(value).strip().upper()
    return value if _CVE_RE.match(value) else None


def _https_json(url: str, *, timeout: int = REQUEST_TIMEOUT):
    import requests

    response = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    return response.json()


# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------

class CisaKevSource:
    """CISA Known Exploited Vulnerabilities catalog (official JSON feed)."""

    name = "cisa-kev"
    url = CISA_KEV_URL

    def __init__(self, fetcher=None):
        self.fetcher = fetcher

    def fetch(self) -> list[dict]:
        try:
            data = (self.fetcher or (lambda: _https_json(self.url)))()
        except Exception as exc:  # noqa: BLE001 - failure is surfaced, not swallowed
            raise AdvisorySourceError(f"cisa-kev fetch failed: {exc}") from exc
        advisories = []
        for item in (data or {}).get("vulnerabilities", [])[:MAX_RESULTS]:
            cve = normalize_cve(item.get("cveID"))
            if not cve:
                continue
            advisories.append({
                "cve_id": cve,
                "source": self.name,
                "source_url": self.url,
                "vendor_project": sanitize_text(item.get("vendorProject"), max_len=120),
                "product": sanitize_text(item.get("product"), max_len=120).lower(),
                "vulnerability_name": sanitize_text(item.get("vulnerabilityName"), max_len=300),
                "summary": sanitize_text(item.get("shortDescription"), max_len=500),
                "date_added": item.get("dateAdded"),
                "required_action": sanitize_text(item.get("requiredAction"), max_len=300),
                "due_date": item.get("dueDate"),
                "known_ransomware_use": item.get("knownRansomwareCampaignUse"),
                "kev_listed": True,
                "affected": [],  # KEV publishes no ranges -> applicability stays qualified
            })
        return advisories


class NvdSource:
    """NVD CVE API 2.0 — CVEs published in a recent window."""

    name = "nvd"
    url = NVD_API_URL

    def __init__(self, fetcher=None):
        self.fetcher = fetcher

    def fetch(self, *, pub_start: str | None = None, pub_end: str | None = None) -> list[dict]:
        params = "resultsPerPage=200"
        if pub_start:
            params += f"&pubStartDate={pub_start}"
        if pub_end:
            params += f"&pubEndDate={pub_end}"
        url = f"{self.url}?{params}"
        try:
            data = (self.fetcher or (lambda: _https_json(url)))()
        except Exception as exc:  # noqa: BLE001
            raise AdvisorySourceError(f"nvd fetch failed: {exc}") from exc
        advisories = []
        for item in (data or {}).get("vulnerabilities", [])[:MAX_RESULTS]:
            cve = item.get("cve") or {}
            cve_id = normalize_cve(cve.get("id"))
            if not cve_id:
                continue
            summary = next((d.get("value") for d in cve.get("descriptions") or []
                            if d.get("lang") == "en"), "")
            severity = None
            metrics = cve.get("metrics") or {}
            for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
                entries = metrics.get(key) or []
                if entries:
                    severity = (entries[0].get("cvssData") or {}).get("baseSeverity") \
                        or entries[0].get("baseSeverity")
                    break
            affected = []
            for config in cve.get("configurations") or []:
                for node in config.get("nodes") or []:
                    for cpe in node.get("cpeMatch") or []:
                        if cpe.get("vulnerable") is False:
                            continue
                        criteria = str(cpe.get("criteria") or "")
                        part = criteria.split(":")
                        product = part[4].replace("_", " ") if len(part) > 4 else None
                        affected.append({
                            "criteria": sanitize_text(criteria, max_len=300),
                            "product": (product or "").lower(),
                            "introduced": cpe.get("versionStartIncluding"),
                            "fixed": cpe.get("versionEndExcluding"),
                            "raw": {"versionEndIncluding": cpe.get("versionEndIncluding")},
                        })
            advisories.append({
                "cve_id": cve_id,
                "source": self.name,
                "source_url": f"https://nvd.nist.gov/vuln/detail/{cve_id}",
                "product": next((a.get("product") for a in affected if a.get("product")), None),
                "vulnerability_name": cve_id,
                "summary": sanitize_text(summary, max_len=500),
                "severity": severity,
                "published_at": cve.get("published"),
                "last_modified_at": cve.get("lastModified"),
                "kev_listed": False,
                "affected": affected,
            })
        return advisories


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------

def _upsert(db, advisory: dict, *, now) -> bool:
    result = db[ADVISORIES].update_one(
        {"cve_id": advisory["cve_id"]},
        {"$set": {**advisory, "retrieved_at": now},
         "$setOnInsert": {"created_at": now}},
        upsert=True)
    return result.upserted_id is not None


def sync_cisa_kev(db, *, fetcher=None, now=None) -> dict:
    now = now or utcnow()
    try:
        advisories = CisaKevSource(fetcher=fetcher).fetch()
    except AdvisorySourceError as exc:
        return {"source": "cisa-kev", "synced": 0, "errors": [str(exc)]}
    created = 0
    for adv in advisories:
        if _upsert(db, adv, now=now):
            created += 1
    return {"source": "cisa-kev", "synced": len(advisories), "created": created, "errors": []}


def sync_nvd_recent(db, *, pub_start: str | None = None, pub_end: str | None = None,
                    fetcher=None, now=None) -> dict:
    now = now or utcnow()
    try:
        advisories = NvdSource(fetcher=fetcher).fetch(pub_start=pub_start, pub_end=pub_end)
    except AdvisorySourceError as exc:
        return {"source": "nvd", "synced": 0, "errors": [str(exc)]}
    created = 0
    for adv in advisories:
        if _upsert(db, adv, now=now):
            created += 1
    return {"source": "nvd", "synced": len(advisories), "created": created, "errors": []}


# ---------------------------------------------------------------------------
# Applicability matching — qualified, never asserted
# ---------------------------------------------------------------------------

def _product_matches(technology: str, product: str | None) -> bool:
    if not technology or not product:
        return False
    tech = technology.lower()
    product = product.lower()
    aliases = PRODUCT_ALIASES.get(tech, [tech])
    return product in aliases or any(product == a for a in aliases) or tech == product


def _applicability_for(observation: dict, advisory: dict) -> tuple[str, str]:
    """Return (status, reason). Conservative by construction."""
    precision = str(observation.get("version_precision") or "UNKNOWN").upper()
    version = observation.get("version")
    affected = advisory.get("affected") or []
    comparable = [a for a in affected if a.get("introduced") is not None or a.get("fixed") is not None]

    if not comparable:
        if advisory.get("kev_listed"):
            return (ADVISORY_POTENTIALLY_RELEVANT,
                    "CVE is listed in CISA KEV; no affected-version range published — applicability unverified for this asset")
        return (ADVISORY_POTENTIALLY_RELEVANT,
                "product matches but the advisory publishes no comparable version range")

    if not version:
        return (ADVISORY_UNVERIFIED,
                "advisory has version ranges but the asset's technology version is unknown")

    if precision == "EXACT":
        matched_in = matched_out = 0
        for rng in comparable:
            result = versions.in_range(version, rng.get("introduced"), rng.get("fixed"))
            if result is True:
                matched_in += 1
            elif result is False:
                matched_out += 1
        if matched_in:
            return (ADVISORY_CONFIRMED,
                    f"observed exact version {version} is inside the advisory's affected range (evidence-based applicability)")
        if matched_out and not matched_in:
            return (ADVISORY_NOT_APPLICABLE,
                    f"observed exact version {version} is outside the advisory's affected range")
        return (ADVISORY_UNVERIFIED, "version could not be compared reliably")

    if precision == "FAMILY":
        return (ADVISORY_UNVERIFIED,
                f"observed version family {version} — not precise enough to confirm applicability")

    return (ADVISORY_UNVERIFIED, "version precision unknown — applicability unverified")


def match_advisories_for_asset(db, asset_id, *, limit: int = 50) -> list[dict]:
    observations = list(db[TECHNOLOGY_OBSERVATIONS].find(
        {"asset_id": asset_id, "status": "ACTIVE"}).limit(500))
    matches: list[dict] = []
    for observation in observations:
        technology = (observation.get("technology") or "").lower()
        aliases = PRODUCT_ALIASES.get(technology, [technology])
        candidates = list(db[ADVISORIES].find(
            {"product": {"$in": aliases}}).limit(200)) if technology else []
        for advisory in candidates:
            status, reason = _applicability_for(observation, advisory)
            if status == ADVISORY_NOT_APPLICABLE and observation.get("version_precision") != "EXACT":
                continue
            matches.append({
                "asset_id": asset_id,
                "technology": technology,
                "version": observation.get("version"),
                "version_precision": observation.get("version_precision"),
                "cve_id": advisory.get("cve_id"),
                "source": advisory.get("source"),
                "source_url": advisory.get("source_url"),
                "severity": advisory.get("severity"),
                "kev_listed": bool(advisory.get("kev_listed")),
                "applicability": status,
                "reason": reason,
                "retrieved_at": advisory.get("retrieved_at"),
                "disclaimer": ("advisory applicability is a review signal; exploitation was never "
                               "attempted and exploitability is not asserted"),
            })
            if len(matches) >= limit:
                return matches
    return matches


def list_advisories(db, *, source: str | None = None, product: str | None = None,
                    cve_id: str | None = None, kev_only: bool = False,
                    limit: int = 50, offset: int = 0) -> dict:
    query: dict = {}
    if source:
        query["source"] = source
    if product:
        query["product"] = product.lower()
    if cve_id:
        query["cve_id"] = normalize_cve(cve_id) or cve_id.upper()
    if kev_only:
        query["kev_listed"] = True
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    total = db[ADVISORIES].count_documents(query)
    items = list(db[ADVISORIES].find(query).sort(
        [("retrieved_at", -1)]).skip(offset).limit(limit))
    return {"items": items, "total": total, "limit": limit, "offset": offset}
