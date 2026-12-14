"""Evidence helpers: every recommendation cites concrete observations."""

from __future__ import annotations

import hashlib
import html
import re

_TAG_RE = re.compile(r"<[^>]*>")


def sanitize_text(value, *, max_len: int = 500) -> str:
    """Strip markup from external (untrusted) content. Never HTML."""
    if value is None:
        return ""
    text = _TAG_RE.sub("", str(value))
    text = html.unescape(text).strip()
    return text[:max_len]


def make_evidence(source: str, detail: str, observed_at, *, ref=None) -> dict:
    return {
        "source": sanitize_text(source, max_len=120),
        "detail": sanitize_text(detail, max_len=500),
        "observed_at": observed_at,
        "ref": sanitize_text(ref, max_len=200) if ref else None,
    }


def dedup_key(*parts) -> str:
    blob = "|".join(sanitize_text(str(p), max_len=200) for p in parts)
    return hashlib.sha1(blob.encode()).hexdigest()
