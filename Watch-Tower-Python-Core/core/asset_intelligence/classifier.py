"""Asset classification: type, cloud provider, technology.

Cloud and technology attributions are *inferred* from passive
signals. Confidence is therefore capped below 1.0 and the evidence
is always stored alongside the classification.
"""

from __future__ import annotations

import re

from core.asset_intelligence import normalizer

# ---------------------------------------------------------------------------
# Cloud provider registry (modular: add entries, not code paths)
# ---------------------------------------------------------------------------

CLOUD_PATTERNS: list[dict] = [
    {"provider": "aws", "service": "s3", "suffixes": (".s3.amazonaws.com", ".s3-website.amazonaws.com"), "confidence": 0.9},
    {"provider": "aws", "service": "cloudfront", "suffixes": (".cloudfront.net",), "confidence": 0.9},
    {"provider": "aws", "service": "ec2", "suffixes": (".compute.amazonaws.com", ".amazonaws.com"), "confidence": 0.85},
    {"provider": "aws", "service": "elasticbeanstalk", "suffixes": (".elasticbeanstalk.com",), "confidence": 0.85},
    {"provider": "azure", "service": "blob", "suffixes": (".blob.core.windows.net",), "confidence": 0.9},
    {"provider": "azure", "service": "web", "suffixes": (".azurewebsites.net", ".scm.azurewebsites.net"), "confidence": 0.85},
    {"provider": "azure", "service": "cdn", "suffixes": (".azureedge.net",), "confidence": 0.85},
    {"provider": "azure", "service": "cloudapp", "suffixes": (".cloudapp.azure.com", ".cloudapp.microsoft.com"), "confidence": 0.8},
    {"provider": "gcp", "service": "storage", "suffixes": (".storage.googleapis.com",), "confidence": 0.9},
    {"provider": "gcp", "service": "appspot", "suffixes": (".appspot.com",), "confidence": 0.85},
    {"provider": "gcp", "service": "run", "suffixes": (".run.app",), "confidence": 0.8},
    {"provider": "cloudflare", "service": "cdn", "suffixes": (".cloudflare.net",), "confidence": 0.85},
    {"provider": "cloudflare", "service": "pages", "suffixes": (".pages.dev",), "confidence": 0.7},
    {"provider": "digitalocean", "service": "spaces", "suffixes": (".digitaloceanspaces.com",), "confidence": 0.85},
    {"provider": "heroku", "service": "dyno", "suffixes": (".herokuapp.com",), "confidence": 0.85},
    {"provider": "vercel", "service": "edge", "suffixes": (".vercel.app",), "confidence": 0.8},
    {"provider": "netlify", "service": "edge", "suffixes": (".netlify.app",), "confidence": 0.8},
]

# ASN -> cloud provider hints (inferred, low confidence).
ASN_CLOUD_HINTS = {
    "AS16509": "aws",
    "AS14618": "aws",
    "AS8075": "azure",
    "AS15169": "gcp",
    "AS13335": "cloudflare",
    "AS14061": "digitalocean",
}


def classify_cloud(hostname: str | None = None, cname: str | None = None, asn: str | None = None) -> dict | None:
    """Return ``{provider, service_type, evidence, confidence}`` or ``None``.

    Never claims definitive ownership: shared CDN/cloud infrastructure
    does not prove a Bug Bounty program owns the IP.
    """
    for candidate, field in ((hostname, "hostname"), (cname, "cname")):
        host = normalizer.normalize_hostname(candidate) if candidate else None
        if not host:
            continue
        for pattern in CLOUD_PATTERNS:
            for suffix in pattern["suffixes"]:
                if host.endswith(suffix):
                    return {
                        "provider": pattern["provider"],
                        "service_type": pattern["service"],
                        "evidence": f"{field} ends with {suffix}",
                        "confidence": pattern["confidence"],
                    }
    if asn:
        normalized = normalizer.normalize_asn(asn)
        if normalized and normalized in ASN_CLOUD_HINTS:
            return {
                "provider": ASN_CLOUD_HINTS[normalized],
                "service_type": "network",
                "evidence": f"ASN {normalized} is operated by {ASN_CLOUD_HINTS[normalized]} (inferred)",
                "confidence": 0.5,
            }
    return None


# ---------------------------------------------------------------------------
# Technology signatures (passive: headers / HTML / TLS metadata only)
# ---------------------------------------------------------------------------

# (name, category, header_regex, html_regex, confidence)
TECH_SIGNATURES: list[tuple[str, str, str | None, str | None, float]] = [
    ("nginx", "Web Server", r"nginx", r"nginx", 0.85),
    ("Apache HTTP Server", "Web Server", r"Apache", r"Apache", 0.85),
    ("Microsoft-IIS", "Web Server", r"Microsoft-IIS", r"Microsoft-IIS", 0.85),
    ("LiteSpeed", "Web Server", r"LiteSpeed", None, 0.8),
    ("Cloudflare", "CDN", r"cloudflare|cf-ray|cf-cache", r"cloudflare", 0.9),
    ("Akamai", "CDN", r"akamaighost|akamai", r"akamai", 0.8),
    ("Fastly", "CDN", r"fastly|via:.*fastly", None, 0.8),
    ("Amazon CloudFront", "CDN", r"cloudfront|x-amz-cf", None, 0.85),
    ("Sucuri", "WAF", r"sucuri|incapsula", r"sucuri", 0.8),
    ("Imperva", "WAF", r"incapsula|imperva", None, 0.8),
    ("WordPress", "CMS", None, r"wp-content|wp-includes|wordpress", 0.85),
    ("Drupal", "CMS", None, r"drupal|sites/default/files", 0.8),
    ("Joomla", "CMS", None, r"joomla|/media/jui/", 0.8),
    ("Django", "Backend Framework", r"django", r"csrfmiddlewaretoken|django", 0.7),
    ("Laravel", "Backend Framework", r"laravel", r"laravel_session|_token", 0.7),
    ("Ruby on Rails", "Backend Framework", r"rails", r"authenticity_token|rails", 0.7),
    ("React", "Frontend Framework", None, r"react|__react|data-reactroot", 0.7),
    ("Vue.js", "Frontend Framework", None, r"vue|__vue|data-v-", 0.7),
    ("jQuery", "JavaScript Library", None, r"jquery", 0.8),
    ("Next.js", "Frontend Framework", None, r"__next|next-data", 0.8),
    ("Shopify", "CMS", r"shopify|shopifycdn", r"shopify|cdn\.shopify\.com", 0.85),
    ("HubSpot", "CMS", r"hubspot", r"hubspot|hs-scripts", 0.8),
    ("Okta", "Authentication Technology", r"okta", r"okta", 0.8),
    ("Auth0", "Authentication Technology", r"auth0", r"auth0", 0.8),
    ("Stripe", "API Technology", r"stripe", r"stripe|js\.stripe\.com", 0.8),
]

_COMPILED = [
    (name, category, re.compile(h, re.I) if h else None, re.compile(b, re.I) if b else None, conf)
    for name, category, h, b, conf in TECH_SIGNATURES
]


def classify_technology(headers: dict | None = None, html: str | None = None) -> list[dict]:
    """Passive technology observations from headers/HTML snippets.

    Versions are only reported when a signature carries an explicit
    version token (e.g. ``nginx/1.24.0``); otherwise ``version`` is
    ``None`` rather than guessed.
    """
    header_blob = " ".join(f"{k}: {v}" for k, v in (headers or {}).items())[:8000]
    html_blob = (html or "")[:50000]
    found: list[dict] = []
    for name, category, header_re, html_re, confidence in _COMPILED:
        evidence = None
        version = None
        if header_re:
            match = header_re.search(header_blob)
            if match:
                evidence = f"header match: {match.group(0)[:80]}"
                version_match = re.search(r"/(\d+(?:\.\d+){0,3})", header_blob[match.start(): match.start() + 60])
                if version_match:
                    version = version_match.group(1)
        if not evidence and html_re:
            match = html_re.search(html_blob)
            if match:
                evidence = f"html match: {match.group(0)[:80]}"
        if evidence:
            found.append(
                {
                    "name": name,
                    "category": category,
                    "version": version,
                    "detection_method": "passive_header" if header_re and evidence.startswith("header") else "passive_html",
                    "evidence": evidence,
                    "confidence": confidence,
                }
            )
    return found
