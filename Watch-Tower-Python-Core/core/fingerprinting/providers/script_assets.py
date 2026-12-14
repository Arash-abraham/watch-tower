"""Script/CSS include-path analysis (static, bounded, no execution)."""

from __future__ import annotations

from core.fingerprinting import html as html_signals
from core.fingerprinting.providers.base import FingerprintProvider
from core.technology_intelligence.models import (
    MATCH_CSS_PATH, MATCH_SCRIPT_PATH, METHOD_PASSIVE,
)
from core.technology_intelligence.taxonomy import (
    CATEGORY_API_TECHNOLOGY, CATEGORY_AUTHENTICATION, CATEGORY_FRONTEND_FRAMEWORK,
    CATEGORY_JAVASCRIPT_LIBRARY,
)


class ScriptAssetProvider(FingerprintProvider):
    name = "script-assets"
    version = "1.0"
    supported_categories = (CATEGORY_JAVASCRIPT_LIBRARY, CATEGORY_FRONTEND_FRAMEWORK,
                            CATEGORY_API_TECHNOLOGY, CATEGORY_AUTHENTICATION)
    match_types = (MATCH_SCRIPT_PATH, MATCH_CSS_PATH)

    def detect(self, target: str, context: dict):
        signals = dict(context.get("signals") or {})
        if not signals.get("scripts") and not signals.get("stylesheets"):
            if not signals.get("html"):
                return []
            signals.update(html_signals.parse_signals(signals["html"]))
        method = context.get("detection_method") or METHOD_PASSIVE
        matches = self.signature_engine.match(signals, match_types=self.match_types)
        return self.normalize_result(matches, method=method, host=target)
