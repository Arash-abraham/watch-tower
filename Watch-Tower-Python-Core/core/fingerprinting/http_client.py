"""Bounded HTTP observation client.

Rules: GET only, no form submission, no authentication, no state
mutation, no JavaScript execution, no cookie persistence, strict
timeouts, response-size caps, and manual redirect handling where
every destination is re-validated and re-authorized.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from core.fingerprinting import security

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 10
DEFAULT_MAX_BYTES = 512_000
DEFAULT_MAX_REDIRECTS = 3
USER_AGENT = "WatchTower-Fingerprint/1.0 (+passive technology observation)"


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int
    headers: dict
    body: str
    cookies: list[str] = field(default_factory=list)
    redirect_chain: list[str] = field(default_factory=list)
    truncated: bool = False


class FetchError(RuntimeError):
    """Network/validation failure during an authorized observation."""


class BoundedHttpClient:
    def __init__(self, *, timeout: int = DEFAULT_TIMEOUT, max_bytes: int = DEFAULT_MAX_BYTES,
                 max_redirects: int = DEFAULT_MAX_REDIRECTS, resolver=None, session=None):
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.max_redirects = max_redirects
        self.resolver = resolver
        self._session = session

    def _get_session(self):
        if self._session is not None:
            return self._session
        import requests
        session = requests.Session()
        session.trust_env = False  # never pick up ambient proxies/credentials
        self._session = session
        return session

    def _read_capped(self, response) -> tuple[str, bool]:
        total = 0
        chunks: list[bytes] = []
        truncated = False
        for chunk in response.iter_content(chunk_size=16_384):
            if not chunk:
                continue
            total += len(chunk)
            if total > self.max_bytes:
                chunks.append(chunk[: self.max_bytes - (total - len(chunk))])
                truncated = True
                break
            chunks.append(chunk)
        try:
            text = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
        except (LookupError, UnicodeDecodeError):
            text = b"".join(chunks).decode("utf-8", errors="replace")
        return text, truncated

    def fetch(self, url: str, *, authorize=None) -> FetchResult:
        """One bounded GET with validated, authorized redirects.

        ``authorize(hostname)`` must raise to veto a host; it is
        invoked for the initial target *and every redirect hop*.
        """
        session = self._get_session()
        redirect_chain: list[str] = []
        current = url
        for _hop in range(self.max_redirects + 1):
            target = security.validate_fingerprint_target(current, resolver=self.resolver)
            if authorize is not None:
                authorize(target["hostname"])
            try:
                response = session.get(
                    current,
                    timeout=self.timeout,
                    stream=True,
                    allow_redirects=False,
                    headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.5"},
                )
            except Exception as exc:  # requests exceptions, socket errors
                raise FetchError(f"fetch failed for {current}: {exc}") from exc
            try:
                raw_sock = getattr(getattr(response, "raw", None), "_connection", None)
                sock = getattr(raw_sock, "sock", None)
                if sock is not None:
                    security.verify_peer(sock.getpeername, target["addresses"])
                if response.is_redirect or response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("Location", "")
                    redirect_chain.append(current)
                    next_target = security.validate_redirect(
                        current, location, resolver=self.resolver, authorize=authorize)
                    current = next_target["url"]
                    continue
                body, truncated = self._read_capped(response)
                cookies = sorted({c.name for c in getattr(response, "cookies", [])} if hasattr(
                    response, "cookies") and response.cookies is not None else set())
                if not cookies:
                    set_cookie = response.headers.get("Set-Cookie", "")
                    cookies = sorted({part.split("=", 1)[0].strip().lower()
                                      for part in set_cookie.split(",") if "=" in part} - {""})
                return FetchResult(
                    url=url, final_url=current, status=response.status_code,
                    headers={str(k).lower(): str(v) for k, v in response.headers.items()},
                    body=body, cookies=[c.lower() for c in cookies],
                    redirect_chain=redirect_chain, truncated=truncated,
                )
            finally:
                try:
                    response.close()
                except Exception:  # pragma: no cover
                    pass
        raise FetchError(f"too many redirects (> {self.max_redirects}) for {url}")
