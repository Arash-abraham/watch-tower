"""HTTP header & response-metadata fingerprinting (passive analysis).

Consumes an already-authorized HTTP observation from
``context["signals"]`` — this provider performs no network I/O of
its own. A missing header is treated as *no information*, never as
proof a technology is absent, and Server headers are weighted as
claims, not truth.
"""

from __future__ import annotations

from core.fingerprinting.providers.base import FingerprintProvider
from core.technology_intelligence.models import (
    MATCH_HEADER, MATCH_HEADER_VALUE, MATCH_RESPONSE_METADATA, METHOD_PASSIVE,
)
from core.technology_intelligence.taxonomy import (
    CATEGORY_AUTHENTICATION, CATEGORY_BACKEND_FRAMEWORK, CATEGORY_CDN_EDGE,
    CATEGORY_CLOUD_PLATFORM, CATEGORY_LANGUAGE_RUNTIME, CATEGORY_WAF,
    CATEGORY_WEB_SERVER,
)


class HttpHeaderProvider(FingerprintProvider):
    name = "http-headers"
    version = "1.0"
    supported_categories = (CATEGORY_WEB_SERVER, CATEGORY_BACKEND_FRAMEWORK,
                            CATEGORY_CDN_EDGE, CATEGORY_WAF, CATEGORY_CLOUD_PLATFORM,
                            CATEGORY_AUTHENTICATION, CATEGORY_LANGUAGE_RUNTIME)
    match_types = (MATCH_HEADER, MATCH_HEADER_VALUE, MATCH_RESPONSE_METADATA)

    def detect(self, target: str, context: dict):
        signals = context.get("signals") or {}
        if not signals.get("headers") and not signals.get("cookies"):
            return []
        method = context.get("detection_method") or METHOD_PASSIVE
        matches = self.signature_engine.match(signals, match_types=self.match_types)
        return self.normalize_result(matches, method=method, host=target)
