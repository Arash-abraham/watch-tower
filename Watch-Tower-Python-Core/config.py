"""Central configuration for the Watch Tower collector.

Every value can be overridden through environment variables (or a local
``.env`` file).  Nothing here is required for the collector to start: the
defaults point at a local MongoDB instance created by ``docker compose``.
"""

from __future__ import annotations

import os
from urllib.parse import quote_plus

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _get(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _get_int(name: str, default: int) -> int:
    try:
        return int(str(_get(name, str(default))).strip())
    except (TypeError, ValueError):
        return default


def _get_float(name: str, default: float) -> float:
    try:
        return float(str(_get(name, str(default))).strip())
    except (TypeError, ValueError):
        return default


def _get_bool(name: str, default: bool = False) -> bool:
    raw = _get(name)
    if raw is None:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def _get_list(name: str, default: list[str]) -> list[str]:
    raw = _get(name)
    if not raw:
        return list(default)
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


def build_mongo_uri() -> str:
    """Build a Mongo connection string.

    ``MONGO_URI`` (or the Laravel-compatible ``DB_URI``) wins when present,
    otherwise the discrete ``DB_*`` variables are used.  This keeps the
    collector compatible with both ``.env`` styles in the repository.
    """
    explicit = _get("MONGO_URI") or _get("DB_URI")
    if explicit:
        return explicit

    host = _get("DB_HOST", "localhost")
    port = _get_int("DB_PORT", 27017)
    user = _get("DB_USER")
    password = _get("DB_PASS")
    credentials = ""
    if user:
        credentials = quote_plus(user)
        if password:
            credentials += f":{quote_plus(password)}"
        credentials += "@"

    uri = f"mongodb://{credentials}{host}:{port}/"
    auth_source = _get("DB_AUTH_SOURCE", "admin")
    if credentials and auth_source:
        uri += f"?authSource={auth_source}"
    return uri


class Config(dict):
    """Dict with attribute access, kept for backwards compatibility."""

    def __init__(self) -> None:
        super().__init__()
        self.update(
            {
                # --- storage -------------------------------------------------
                "MONGO_URI": build_mongo_uri(),
                "DB_NAME": _get("DB_NAME", "watch-tower"),
                "DB_HOST": _get("DB_HOST", "localhost"),
                "DB_PORT": _get_int("DB_PORT", 27017),
                "DB_USER": _get("DB_USER"),
                "DB_PASS": _get("DB_PASS"),
                "MONGO_TIMEOUT_MS": _get_int("MONGO_TIMEOUT_MS", 8000),
                # --- collection ---------------------------------------------
                "SOURCES": _get_list(
                    "SOURCES", ["bugcrowd", "hackerone", "yeswehack", "intigriti"]
                ),
                "BOUNTY_DATA_BASE_URL": _get(
                    "BOUNTY_DATA_BASE_URL",
                    "https://raw.githubusercontent.com/arkadiyt/"
                    "bounty-targets-data/main/data",
                ),
                "REQUEST_TIMEOUT": _get_int("REQUEST_TIMEOUT", 60),
                "REQUEST_RETRIES": _get_int("REQUEST_RETRIES", 3),
                "SCAN_INTERVAL_SECONDS": _get_int("SCAN_INTERVAL_SECONDS", 1800),
                "WATCH_DIR": _get("WATCH_DIR", BASE_DIR),
                "DEACTIVATE_MISSING": _get_bool("DEACTIVATE_MISSING", True),
                # --- notifications ------------------------------------------
                "TELEGRAM_BOT_TOKEN": _get("TELEGRAM_BOT_TOKEN"),
                "TELEGRAM_CHAT_ID": _get("TELEGRAM_CHAT_ID"),
                "DISCORD_WEBHOOK_URL": _get("DISCORD_WEBHOOK_URL"),
                "NOTIFY_ON_FIRST_SEEN": _get_bool("NOTIFY_ON_FIRST_SEEN", True),
                "NOTIFY_MAX_ITEMS": _get_int("NOTIFY_MAX_ITEMS", 40),
                # --- asset intelligence -------------------------------------
                "ASSET_NOTIFY_EVENTS": _get_list(
                    "ASSET_NOTIFY_EVENTS",
                    [
                        "asset_discovered",
                        "dns_record_added",
                        "dns_record_removed",
                        "certificate_discovered",
                        "certificate_expiring",
                        "technology_changed",
                        "scope_classification_changed",
                    ],
                ),
                "ASSET_NOTIFY_MAX_ITEMS": _get_int("ASSET_NOTIFY_MAX_ITEMS", 30),
                "ASSET_NOTIFY_COOLDOWN_SECONDS": _get_int("ASSET_NOTIFY_COOLDOWN_SECONDS", 900),
                "ASSET_INACTIVE_AFTER_MISSES": _get_int("ASSET_INACTIVE_AFTER_MISSES", 3),
                "ASSET_CERT_EXPIRY_DAYS": _get_int("ASSET_CERT_EXPIRY_DAYS", 30),
                # --- scope intelligence -------------------------------------
                "SCOPE_NOTIFY_MIN_PRIORITY": _get(
                    "SCOPE_NOTIFY_MIN_PRIORITY", "MEDIUM"
                ),
                "SCOPE_NOTIFY_MAX_ITEMS": _get_int("SCOPE_NOTIFY_MAX_ITEMS", 30),
                "SCOPE_NOTIFY_COOLDOWN_SECONDS": _get_int(
                    "SCOPE_NOTIFY_COOLDOWN_SECONDS", 900
                ),
                "SCOPE_ASYNC_IMPACT_THRESHOLD": _get_int(
                    "SCOPE_ASYNC_IMPACT_THRESHOLD", 2000
                ),
                # --- technology intelligence --------------------------------
                "TECH_NOTIFY_MIN_PRIORITY": _get("TECH_NOTIFY_MIN_PRIORITY", "MEDIUM"),
                "TECH_NOTIFY_MAX_ITEMS": _get_int("TECH_NOTIFY_MAX_ITEMS", 30),
                "TECH_NOTIFY_COOLDOWN_SECONDS": _get_int(
                    "TECH_NOTIFY_COOLDOWN_SECONDS", 900
                ),
                "TECH_NOTIFY_MUTED_PROGRAMS": _get_list(
                    "TECH_NOTIFY_MUTED_PROGRAMS", []
                ),
                "TECH_REMOVAL_MISS_THRESHOLD": _get_int(
                    "TECH_REMOVAL_MISS_THRESHOLD", 3
                ),
                "TECH_CONFIDENCE_CHANGE_THRESHOLD": _get_float(
                    "TECH_CONFIDENCE_CHANGE_THRESHOLD", 0.15
                ),
                "TECH_FETCH_TIMEOUT": _get_int("TECH_FETCH_TIMEOUT", 10),
                "TECH_FETCH_MAX_BYTES": _get_int("TECH_FETCH_MAX_BYTES", 512000),
                "TECH_FETCH_MAX_REDIRECTS": _get_int("TECH_FETCH_MAX_REDIRECTS", 3),
                "TECH_FINGERPRINT_INTERVAL_HOURS": _get_int(
                    "TECH_FINGERPRINT_INTERVAL_HOURS", 24
                ),
                "TECH_JOB_MAX_ATTEMPTS": _get_int("TECH_JOB_MAX_ATTEMPTS", 3),
                "TECH_JOB_DRAIN_LIMIT": _get_int("TECH_JOB_DRAIN_LIMIT", 10),
                "TECH_PROGRAM_JOB_ASSET_LIMIT": _get_int(
                    "TECH_PROGRAM_JOB_ASSET_LIMIT", 25
                ),
                "TECH_SIGNATURE_PATH": _get("TECH_SIGNATURE_PATH"),
                "TECH_ADVISORY_SOURCES": _get_list(
                    "TECH_ADVISORY_SOURCES", ["osv", "ghsa"]
                ),
                # --- smart intelligence (Module 04) -------------------------
                "INTEL_DEDUP_WINDOW_HOURS": _get_int("INTEL_DEDUP_WINDOW_HOURS", 24),
                "INTEL_CORRELATION_WINDOW_HOURS": _get_int(
                    "INTEL_CORRELATION_WINDOW_HOURS", 48
                ),
                "INTEL_AUTO_REOPEN": _get_bool("INTEL_AUTO_REOPEN", True),
                "INTEL_NOTIFY_MIN_PRIORITY": _get("INTEL_NOTIFY_MIN_PRIORITY", "HIGH"),
                "INTEL_NOTIFY_MAX_ITEMS": _get_int("INTEL_NOTIFY_MAX_ITEMS", 20),
                "INTEL_NOTIFY_COOLDOWN_SECONDS": _get_int(
                    "INTEL_NOTIFY_COOLDOWN_SECONDS", 900
                ),
                "INTEL_WEIGHTS": {
                    "scope_expansion": _get_int("INTEL_WEIGHT_SCOPE_EXPANSION", 20),
                    "new_asset_significance": _get_int("INTEL_WEIGHT_NEW_ASSET", 15),
                    "technology_change": _get_int("INTEL_WEIGHT_TECH_CHANGE", 15),
                    "advisory_relevance": _get_int("INTEL_WEIGHT_ADVISORY", 15),
                    "infrastructure_change": _get_int(
                        "INTEL_WEIGHT_INFRASTRUCTURE", 10
                    ),
                    "affected_assets": _get_int("INTEL_WEIGHT_AFFECTED_ASSETS", 10),
                    "observation_confidence": _get_int("INTEL_WEIGHT_CONFIDENCE", 10),
                    "program_context": _get_int("INTEL_WEIGHT_PROGRAM_CONTEXT", 5),
                },
                # --- findings (Module 07) ----------------------------------
                "FINDING_NOTIFY_ENABLED": _get_bool("FINDING_NOTIFY_ENABLED", True),
                "FINDING_NOTIFY_MAX_ITEMS": _get_int("FINDING_NOTIFY_MAX_ITEMS", 20),
                "FINDING_NOTIFY_COOLDOWN_SECONDS": _get_int(
                    "FINDING_NOTIFY_COOLDOWN_SECONDS", 900
                ),
                # --- service ------------------------------------------------
                "API_HOST": _get("API_HOST", "0.0.0.0"),
                "API_PORT": _get_int("API_PORT", 8080),
                "LOG_LEVEL": (_get("LOG_LEVEL", "INFO") or "INFO").upper(),
            }
        )

    def __getattr__(self, key: str):
        try:
            return self[key]
        except KeyError:
            return None

    def __setattr__(self, key: str, value) -> None:
        self[key] = value


config = Config()
