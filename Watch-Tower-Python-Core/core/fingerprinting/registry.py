"""Provider registry for the fingerprinting engine."""

from __future__ import annotations

from core.fingerprinting.providers.dns_infrastructure import DnsInfrastructureProvider
from core.fingerprinting.providers.html_content import HtmlContentProvider
from core.fingerprinting.providers.http_headers import HttpHeaderProvider
from core.fingerprinting.providers.script_assets import ScriptAssetProvider
from core.fingerprinting.providers.tls_metadata import TlsMetadataProvider


def build_providers(signature_engine, db) -> list:
    """Instantiate the default provider set.

    HTTP/HTML/script providers analyze supplied signals (passive
    analysis of an authorized observation); TLS and DNS providers
    read existing Module 01 collections.
    """
    return [
        HttpHeaderProvider(signature_engine),
        HtmlContentProvider(signature_engine),
        ScriptAssetProvider(signature_engine),
        TlsMetadataProvider(signature_engine, db=db),
        DnsInfrastructureProvider(signature_engine, db=db),
    ]
