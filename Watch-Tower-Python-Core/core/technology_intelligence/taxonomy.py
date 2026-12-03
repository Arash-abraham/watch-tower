"""Canonical technology taxonomy (12 categories).

The taxonomy is data, not behaviour: categories carry flags that the
engine enforces (``evidence_only`` categories must never trigger any
connection to the technology itself — databases and language runtimes
are classified purely from already-collected evidence).
"""

from __future__ import annotations

CATEGORY_WEB_SERVER = "WEB_SERVER"
CATEGORY_BACKEND_FRAMEWORK = "BACKEND_FRAMEWORK"
CATEGORY_FRONTEND_FRAMEWORK = "FRONTEND_FRAMEWORK"
CATEGORY_JAVASCRIPT_LIBRARY = "JAVASCRIPT_LIBRARY"
CATEGORY_CMS = "CMS"
CATEGORY_CDN_EDGE = "CDN_EDGE"
CATEGORY_WAF = "WAF"
CATEGORY_CLOUD_PLATFORM = "CLOUD_PLATFORM"
CATEGORY_DATABASE = "DATABASE"
CATEGORY_API_TECHNOLOGY = "API_TECHNOLOGY"
CATEGORY_AUTHENTICATION = "AUTHENTICATION"
CATEGORY_LANGUAGE_RUNTIME = "LANGUAGE_RUNTIME"

# Authentication sub-kinds: a protocol (OAuth2, SAML) is not the same
# thing as an identity provider (Okta, Auth0); both live in the
# AUTHENTICATION category but carry an ``auth_kind``.
AUTH_KIND_PROTOCOL = "PROTOCOL"
AUTH_KIND_IDENTITY_PROVIDER = "IDENTITY_PROVIDER"

CATEGORIES: dict[str, dict] = {
    CATEGORY_WEB_SERVER: {"label": "Web Server", "evidence_only": False},
    CATEGORY_BACKEND_FRAMEWORK: {"label": "Backend Framework", "evidence_only": False},
    CATEGORY_FRONTEND_FRAMEWORK: {"label": "Frontend Framework", "evidence_only": False},
    CATEGORY_JAVASCRIPT_LIBRARY: {"label": "JavaScript Library", "evidence_only": False},
    CATEGORY_CMS: {"label": "CMS", "evidence_only": False},
    CATEGORY_CDN_EDGE: {"label": "CDN / Edge", "evidence_only": False},
    CATEGORY_WAF: {"label": "WAF", "evidence_only": False},
    CATEGORY_CLOUD_PLATFORM: {"label": "Cloud Platform", "evidence_only": False},
    # Databases are classified from evidence only (headers, error
    # strings, cookies already collected). The engine must never open
    # a connection to a database because of a classification.
    CATEGORY_DATABASE: {"label": "Database", "evidence_only": True},
    CATEGORY_API_TECHNOLOGY: {"label": "API Technology", "evidence_only": False},
    CATEGORY_AUTHENTICATION: {"label": "Authentication", "evidence_only": False},
    # Languages/runtimes likewise: evidence only, never probed.
    CATEGORY_LANGUAGE_RUNTIME: {"label": "Language / Runtime", "evidence_only": True},
}

# Legacy Module 01 classifier labels -> canonical categories.
LEGACY_ALIASES = {
    "Web Server": CATEGORY_WEB_SERVER,
    "Backend Framework": CATEGORY_BACKEND_FRAMEWORK,
    "Frontend Framework": CATEGORY_FRONTEND_FRAMEWORK,
    "JavaScript Library": CATEGORY_JAVASCRIPT_LIBRARY,
    "CMS": CATEGORY_CMS,
    "CDN": CATEGORY_CDN_EDGE,
    "WAF": CATEGORY_WAF,
    "Authentication Technology": CATEGORY_AUTHENTICATION,
    "API Technology": CATEGORY_API_TECHNOLOGY,
}


def is_valid_category(category: str) -> bool:
    return category in CATEGORIES


def is_evidence_only(category: str) -> bool:
    meta = CATEGORIES.get(category)
    return bool(meta and meta["evidence_only"])


def normalize_category(raw: str | None) -> str | None:
    """Map a raw/legacy category label to the canonical taxonomy."""
    if not raw:
        return None
    if raw in CATEGORIES:
        return raw
    if raw in LEGACY_ALIASES:
        return LEGACY_ALIASES[raw]
    candidate = raw.strip().upper().replace(" ", "_").replace("/", "_").replace("-", "_")
    return candidate if candidate in CATEGORIES else None


def category_label(category: str) -> str:
    meta = CATEGORIES.get(category)
    return meta["label"] if meta else category
