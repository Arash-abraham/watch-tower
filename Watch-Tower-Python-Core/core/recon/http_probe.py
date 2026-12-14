"""Internal, policy-bounded HTTP service probing.

Used by the ``http_probe`` step when no httpx binary is installed (and
by tests). Guarantees, on top of the Scope Authorization Gate:

* at most ``redirect_limit`` redirects, each hop re-authorized;
* at most ``max_response_bytes`` of body read;
* connect/read timeouts from the policy;
* private/reserved/metadata destinations refused before connecting;
* no cookies, no auth, no custom headers beyond a neutral UA.
"""

from __future__ import annotations

import logging
import re
from typing import Callable
from urllib.parse import urljoin

import requests

from core.recon import policy_engine, target_validator
from core.recon.scope_gate import ScopeAuthorizationError, ScopeAuthorizationGate

log = logging.getLogger(__name__)

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
USER_AGENT = "WatchTower-Recon/1.0 (+passive security monitoring)"


def _title(body: str) -> str | None:
    match = _TITLE_RE.search(body)
    if not match:
        return None
    text = re.sub(r"\s+", " ", match.group(1)).strip()
    return text[:200] or None


def probe_url(gate: ScopeAuthorizationGate, url: str, *, policy: dict,
              cancel_check: Callable[[], bool] | None = None,
              rate_limiter=None, run_id=None) -> dict:
    """Probe one URL following at most policy.redirect_limit authorized hops."""
    max_hops = int(policy.get("redirect_limit", 5))
    max_bytes = int(policy.get("max_response_bytes", 1_000_000))
    connect_timeout = int(policy.get("connect_timeout_seconds", 5))
    read_timeout = int(policy.get("read_timeout_seconds", 10))

    current = url
    hops: list[str] = []
    for _ in range(max_hops + 1):
        if cancel_check is not None and cancel_check():
            raise ScopeAuthorizationError("cancelled before request")
        decision = gate.authorize_url(current, operation="http_probe",
                                      run_id=run_id, policy=policy)
        if rate_limiter is not None:
            rate_limiter.acquire()
        response = requests.request(
            "GET", current,
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            timeout=(connect_timeout, read_timeout),
            allow_redirects=False,
            stream=True,
        )
        if response.is_redirect or response.is_permanent_redirect:
            location = response.headers.get("Location")
            hops.append(f"{response.status_code} -> {location}")
            if not location:
                break
            current = urljoin(current, location)
            continue
        body = b""
        truncated = False
        for chunk in response.iter_content(chunk_size=64 * 1024):
            body += chunk
            if len(body) >= max_bytes:
                truncated = True
                body = body[:max_bytes]
                break
        text = body.decode("utf-8", "replace")
        return {
            "url": current,
            "final_url": current,
            "status_code": response.status_code,
            "title": _title(text),
            "server": response.headers.get("Server"),
            "content_length": response.headers.get("Content-Length"),
            "content_type": response.headers.get("Content-Type"),
            "body_bytes": len(body),
            "truncated": truncated,
            "redirects": hops,
            "type": "http_service",
            "source": "internal-prober",
        }
    raise ScopeAuthorizationError(
        f"redirect limit ({max_hops}) exceeded for {url!r} — denied")


def probe_host(gate: ScopeAuthorizationGate, host: str, *, policy: dict,
               cancel_check: Callable[[], bool] | None = None,
               rate_limiter=None, run_id=None,
               ports: tuple[int, ...] = (443, 80)) -> list[dict]:
    """Probe https first, fall back to http; authorized targets only."""
    results = []
    for scheme in ("https", "http"):
        port = 443 if scheme == "https" else 80
        if not policy_engine.check_port(policy, port):
            continue
        url = f"{scheme}://{host}"
        try:
            results.append(probe_url(gate, url, policy=policy,
                                     cancel_check=cancel_check,
                                     rate_limiter=rate_limiter, run_id=run_id))
        except ScopeAuthorizationError:
            raise
        except requests.RequestException as exc:
            log.info("probe of %s failed: %s", url, exc)
        except Exception as exc:  # noqa: BLE001 - one bad host must not kill the run
            log.warning("unexpected probe error for %s: %s", url, exc)
        if results:
            break
    return results
