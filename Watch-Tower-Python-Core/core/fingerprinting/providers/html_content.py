"""Static HTML/meta analysis (no JavaScript execution, ever)."""

from __future__ import annotations

from core.fingerprinting import html as html_signals
from core.fingerprinting.providers.base import FingerprintProvider
from core.technology_intelligence.models import (
    MATCH_HTML_CONTENT, MATCH_HTML_META, MATCH_URL_PATTERN, METHOD_PASSIVE,
)
from core.technology_intelligence.taxonomy import (
    CATEGORY_API_TECHNOLOGY, CATEGORY_AUTHENTICATION, CATEGORY_BACKEND_FRAMEWORK,
    CATEGORY_CMS, CATEGORY_DATABASE, CATEGORY_FRONTEND_FRAMEWORK,
)


class HtmlContentProvider(FingerprintProvider):
    name = "html-content"
    version = "1.0"
    supported_categories = (CATEGORY_CMS, CATEGORY_FRONTEND_FRAMEWORK,
                            CATEGORY_BACKEND_FRAMEWORK, CATEGORY_API_TECHNOLOGY,
                            CATEGORY_AUTHENTICATION, CATEGORY_DATABASE)
    match_types = (MATCH_HTML_META, MATCH_HTML_CONTENT, MATCH_URL_PATTERN)

    def detect(self, target: str, context: dict):
        signals = dict(context.get("signals") or {})
        if not signals.get("html") and not signals.get("url"):
            return []
        if "meta" not in signals and signals.get("html"):
            signals.update(html_signals.parse_signals(signals["html"]))
        method = context.get("detection_method") or METHOD_PASSIVE
        matches = self.signature_engine.match(signals, match_types=self.match_types)
        return self.normalize_result(matches, method=method, host=target)
