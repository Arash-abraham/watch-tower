"""Static, bounded HTML analysis.

JavaScript is never executed and no browser automation is used —
only regex extraction over a size-capped HTML string.
"""

from __future__ import annotations

import re

MAX_HTML = 200_000

_META_RE = re.compile(
    r"<meta\s[^>]{0,500}?>", re.IGNORECASE)
_ATTR_RE = re.compile(
    r"(name|property|content)\s*=\s*(\"[^\"]{0,500}\"|'[^']{0,500}'|[^\s>]{0,500})",
    re.IGNORECASE)
_SCRIPT_RE = re.compile(
    r"<script\s[^>]{0,500}?src\s*=\s*(\"[^\"]{0,800}\"|'[^']{0,800}'|[^\s>]{0,800})",
    re.IGNORECASE)
_LINK_RE = re.compile(r"<link\s[^>]{0,800}?>", re.IGNORECASE)
_HREF_RE = re.compile(r"href\s*=\s*(\"[^\"]{0,800}\"|'[^']{0,800}'|[^\s>]{0,800})", re.IGNORECASE)


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
        return value[1:-1]
    return value


def parse_signals(html: str | None) -> dict:
    """Extract meta tags, script srcs and stylesheet hrefs."""
    html = (html or "")[:MAX_HTML]
    meta: dict[str, str] = {}
    for tag in _META_RE.findall(html)[:300]:
        name = content = None
        for attr, raw in _ATTR_RE.findall(tag):
            if attr.lower() in ("name", "property") and name is None:
                name = _unquote(raw).lower()
            elif attr.lower() == "content":
                content = _unquote(raw)
        if name and content is not None and name not in meta:
            meta[name] = content

    scripts = [_unquote(m) for m in _SCRIPT_RE.findall(html)[:300]]

    stylesheets: list[str] = []
    for tag in _LINK_RE.findall(html)[:300]:
        if re.search(r"rel\s*=\s*[\"']?stylesheet", tag, re.IGNORECASE):
            href = _HREF_RE.search(tag)
            if href:
                stylesheets.append(_unquote(href.group(1)))

    return {"meta": meta, "scripts": scripts, "stylesheets": stylesheets}
