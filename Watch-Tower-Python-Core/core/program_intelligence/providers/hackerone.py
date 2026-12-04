"""HACKERONE public program provider (dataset-backed, public data only)."""

from core.program_intelligence.providers.base import BaseBountyProvider


class Provider(BaseBountyProvider):
    source = "hackerone"
