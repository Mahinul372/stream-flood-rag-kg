"""Bounded, cached, retrying HTTP client for the Severn source APIs.

Stdlib only.  Every request is explicit and bounded:

* https only, and only to an allow-listed official host;
* a hard ``max_bytes`` cap on the response body (checked while reading);
* a timeout, a small retry budget with exponential backoff on
  429/5xx and transport errors, and no retry on other 4xx;
* an optional on-disk cache under a caller-supplied directory.  Cache
  entries carry a sidecar with the URL, fetch time, status and SHA-256,
  and expire after ``cache_ttl_days``.  Callers that handle
  licence-restricted data (NRFA) pass a short TTL and a cache directory
  that is never committed; see ``ingestion.nrfa``.

The transport is injectable so unit tests never touch the network.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Mapping

ALLOWED_HOSTS = frozenset({"environment.data.gov.uk", "nrfaapps.ceh.ac.uk"})
USER_AGENT = (
    "stream-flood-rag-kg/0.2 (River Severn research; bounded requests; "
    "contact via repository)"
)
DEFAULT_MAX_BYTES = 8_000_000
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class HttpError(RuntimeError):
    """A bounded request failed (status, size cap, or transport)."""

    def __init__(self, message: str, *, url: str = "", status: int | None = None):
        super().__init__(message)
        self.url = url
        self.status = status


@dataclass(frozen=True)
class HttpResponse:
    url: str
    status: int
    body: bytes
    fetched_at: datetime
    from_cache: bool = False

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()

    def json(self) -> object:
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HttpError(f"response from {self.url} is not valid JSON: {exc}",
                            url=self.url, status=self.status) from exc


# Transport signature: (url, headers, timeout, max_bytes) -> (status, body)
Transport = Callable[[str, Mapping[str, str], float, int], "tuple[int, bytes]"]


def _urllib_transport(url: str, headers: Mapping[str, str], timeout: float,
                      max_bytes: int) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers=dict(headers), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(max_bytes + 1)
            return int(response.status), body
    except urllib.error.HTTPError as exc:
        # Read a bounded slice of the error body for diagnostics.
        try:
            body = exc.read(4096)
        except Exception:  # pragma: no cover - defensive
            body = b""
        return int(exc.code), body


def build_url(base: str, path: str, params: Mapping[str, object] | None = None) -> str:
    """Join ``base`` + ``path`` and encode query params deterministically.

    ``None`` values are dropped; boolean ``True`` becomes a bare flag
    (``?latest``), which the EA APIs use.
    """
    url = base.rstrip("/") + "/" + path.lstrip("/")
    if params:
        parts: list[str] = []
        for key in sorted(params):
            value = params[key]
            if value is None or value is False:
                continue
            if value is True:
                parts.append(urllib.parse.quote(str(key), safe=""))
            else:
                parts.append(
                    urllib.parse.quote(str(key), safe="")
                    + "="
                    + urllib.parse.quote(str(value), safe=",")
                )
        if parts:
            url += "?" + "&".join(parts)
    return url


class BoundedHttpClient:
    """GET-only client with allow-list, size cap, retries and cache."""

    def __init__(
        self,
        *,
        cache_dir: Path | str | None = None,
        cache_ttl_days: float = 7.0,
        timeout_seconds: float = 60.0,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_retries: int = 3,
        backoff_seconds: float = 1.0,
        transport: Transport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self.cache_ttl = timedelta(days=cache_ttl_days)
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self._transport = transport or _urllib_transport
        self._sleep = sleep
        self._now = now or (lambda: datetime.now(timezone.utc))

    # -- cache ---------------------------------------------------------
    def _cache_paths(self, url: str) -> tuple[Path, Path]:
        assert self.cache_dir is not None
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{key}.body", self.cache_dir / f"{key}.json"

    def _read_cache(self, url: str) -> HttpResponse | None:
        if self.cache_dir is None:
            return None
        body_path, meta_path = self._cache_paths(url)
        if not (body_path.exists() and meta_path.exists()):
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            fetched_at = datetime.fromisoformat(meta["fetched_at"])
            body = body_path.read_bytes()
        except (OSError, ValueError, KeyError):
            return None
        if meta.get("url") != url:
            return None
        if hashlib.sha256(body).hexdigest() != meta.get("sha256"):
            return None
        if self._now() - fetched_at > self.cache_ttl:
            return None
        return HttpResponse(url=url, status=int(meta.get("status", 200)),
                            body=body, fetched_at=fetched_at, from_cache=True)

    def _write_cache(self, response: HttpResponse) -> None:
        if self.cache_dir is None:
            return
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        body_path, meta_path = self._cache_paths(response.url)
        body_path.write_bytes(response.body)
        meta_path.write_text(json.dumps({
            "url": response.url,
            "status": response.status,
            "fetched_at": response.fetched_at.isoformat(),
            "sha256": response.sha256,
            "bytes": len(response.body),
            "cache_ttl_days": self.cache_ttl.total_seconds() / 86400.0,
        }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # -- request -------------------------------------------------------
    def get(self, url: str, *, use_cache: bool = True) -> HttpResponse:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or parsed.netloc not in ALLOWED_HOSTS:
            raise HttpError(
                f"refusing non-allow-listed URL {url!r}; allowed hosts: "
                f"{sorted(ALLOWED_HOSTS)}", url=url)
        if use_cache:
            cached = self._read_cache(url)
            if cached is not None:
                return cached
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                status, body = self._transport(
                    url, headers, self.timeout_seconds, self.max_bytes)
            except Exception as exc:  # transport-level failure: retryable
                last_error = exc
                status, body = 0, b""
            if status == 200:
                if len(body) > self.max_bytes:
                    raise HttpError(
                        f"response from {url} exceeds max_bytes={self.max_bytes}",
                        url=url, status=status)
                response = HttpResponse(url=url, status=status, body=body,
                                        fetched_at=self._now())
                self._write_cache(response)
                return response
            if status in RETRYABLE_STATUS or status == 0:
                last_error = HttpError(
                    f"GET {url} returned retryable status {status}",
                    url=url, status=status or None)
                if attempt < self.max_retries:
                    self._sleep(self.backoff_seconds * (2 ** attempt))
                    continue
                raise last_error
            raise HttpError(
                f"GET {url} failed with status {status}: "
                f"{body[:200].decode('utf-8', 'replace')}",
                url=url, status=status)
        raise HttpError(f"GET {url} failed: {last_error}", url=url)  # pragma: no cover

    def get_json(self, url: str, *, use_cache: bool = True) -> tuple[object, HttpResponse]:
        response = self.get(url, use_cache=use_cache)
        return response.json(), response
