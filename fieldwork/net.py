"""Polite HTTP: one User-Agent that names the project and a contact, a floor
between requests to the same host, short timeouts, one retry on 429/5xx."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

CONTACT = os.environ.get("FIELDWORK_CONTACT", "")
USER_AGENT = f"Fieldwork/0.1 (personal job search; {CONTACT or 'no contact set'})"
_MIN_GAP = 1.5          # seconds between calls to one host
_last_call: dict[str, float] = {}


class FetchError(RuntimeError):
    pass


def get_json(url: str, params: dict | None = None, headers: dict | None = None,
             body: dict | None = None, timeout: float = 25.0):
    if params:
        url = f"{url}{'&' if '?' in url else '?'}{urllib.parse.urlencode(params, doseq=True)}"
    host = urllib.parse.urlsplit(url).netloc
    wait = _MIN_GAP - (time.monotonic() - _last_call.get(host, 0.0))
    if wait > 0:
        time.sleep(wait)
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    hdrs.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    for attempt in (1, 2):
        req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                _last_call[host] = time.monotonic()
                return json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            _last_call[host] = time.monotonic()
            if e.code in (429, 500, 502, 503, 504) and attempt == 1:
                time.sleep(int(e.headers.get("Retry-After", "10") or 10))
                continue
            raise FetchError(f"{host}: HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            _last_call[host] = time.monotonic()
            if attempt == 1:
                time.sleep(3)
                continue
            raise FetchError(f"{host}: {e}") from e
    raise FetchError(f"{host}: gave up")
