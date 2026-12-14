"""Content-addressed response store. One capture directory per attempt series."""

import datetime as dt
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

UTC = dt.UTC
HOSTS = {
    "data.sec.gov",
    "www.sec.gov",
    "www.nasdaqtrader.com",
    "api.finra.org",
    "cdn.finra.org",
}
LIMIT = 64 * 1024 * 1024


def now():
    return dt.datetime.now(UTC).isoformat()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, body, ua):
    headers = {"User-Agent": ua, "Accept-Encoding": "identity"}
    if body is not None:
        headers.update(
            {"Accept": "application/json", "Content-Type": "application/json"}
        )
    req = urllib.request.Request(
        url, data=encode(body) if body is not None else None, headers=headers
    )
    with urllib.request.build_opener(NoRedirect).open(req, timeout=45) as r:
        data = r.read(LIMIT + 1)
        check(r.status == 200 and 0 < len(data) <= LIMIT, "response size/status")
        if r.getheader("Content-Length"):
            check(len(data) == int(r.getheader("Content-Length")), "short response")
        return data, {
            k: r.getheader(k)
            for k in ("record-limit", "record-offset", "record-total")
            if r.getheader(k) is not None
        }


class Store:
    def __init__(self, root, live=False, transport=fetch):
        self.root = Path(root)
        self.live = live
        self.transport = transport
        self.ua = os.environ.get("SEC_USER_AGENT", "").strip()
        if live:
            check(self.ua, "set SEC_USER_AGENT with project contact")
        self.lock = threading.Lock()
        self.last = 0
        self.used = {}

    def request(self, key, url, body=None):
        check(re.fullmatch("[a-zA-Z0-9_-]+", key), "invalid key")
        u = urlsplit(url)
        check(
            u.scheme == "https" and u.netloc in HOSTS and not u.fragment,
            "unapproved host",
        )
        meta = self.root / "records" / (key + ".json")
        if meta.exists():
            m = json.loads(meta.read_bytes())
            check(
                m["url"] == url and m["request"] == body,
                "request identity mismatch: " + key,
            )
            check(re.fullmatch("[0-9a-f]{64}", m["sha256"]), "invalid digest")
            data = (self.root / "raw" / m["sha256"]).read_bytes()
            check(
                sha(data) == m["sha256"] and len(data) == m["bytes"],
                "corrupt response: " + key,
            )
        else:
            check(self.live, "missing response: " + key)
            for attempt in range(3):
                with self.lock:
                    time.sleep(max(0, 0.30 - (time.monotonic() - self.last)))
                    self.last = time.monotonic()
                try:
                    data, headers = self.transport(url, body, self.ua)
                    break
                except (OSError, TimeoutError) as exc:
                    code = getattr(exc, "code", 0)
                    retry = code in (0, 429, 500, 502, 503, 504)
                    if not retry or attempt == 2:
                        raise ValueError(f"{key} HTTP/network {code}") from None
                    time.sleep((10 if code == 429 else 2) * (2**attempt))
            m = {
                "url": url,
                "request": body,
                "received": now(),
                "sha256": sha(data),
                "bytes": len(data),
            }
            if headers:
                m["pagination"] = headers
            atomic(self.root / "raw" / m["sha256"], data)
            atomic(meta, encode(m))
        with self.lock:
            self.used[key] = m
        return data
