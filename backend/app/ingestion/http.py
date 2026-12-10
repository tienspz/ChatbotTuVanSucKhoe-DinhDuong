"""Polite HTTP client: retries, backoff, rate limits, robots.txt and checksums."""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx


USER_AGENT = "HealthNutritionBot-Research/1.0 (+https://viendinhduong.vn; research data ingestion)"
RETRY_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}
DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
    "Accept-Language": "vi,en;q=0.8",
}


class FetchError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, url: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.url = url


@dataclass(frozen=True)
class FetchResult:
    url: str
    final_url: str
    status_code: int
    content_type: str
    encoding: str
    text: str
    content: bytes
    sha256: str
    headers: dict[str, str] = field(default_factory=dict)
    fetched_at: str = ""

    @property
    def size(self) -> int:
        return len(self.content)


class PoliteFetcher:
    """Small, deterministic fetcher used by every source adapter."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        timeout: float = 30.0,
        max_bytes: int = 50 * 1024 * 1024,
        retries: int = 3,
        backoff_seconds: float = 1.0,
        min_interval_seconds: float = 1.0,
        respect_robots: bool = True,
        user_agent: str = USER_AGENT,
    ) -> None:
        self._client = client or httpx.Client(
            follow_redirects=True,
            timeout=timeout,
            headers={**DEFAULT_HEADERS, "User-Agent": user_agent},
        )
        self._owns_client = client is None
        self._timeout = timeout
        self._max_bytes = max_bytes
        self._retries = max(0, retries)
        self._backoff = max(0.0, backoff_seconds)
        self._min_interval = max(0.0, min_interval_seconds)
        self._respect_robots = respect_robots
        self._user_agent = user_agent
        self._last_request: dict[str, float] = {}
        self._robots_cache: dict[str, RobotFileParser | None] = {}

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "PoliteFetcher":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        save_to: Path | None = None,
    ) -> FetchResult:
        self._validate_url(url)
        if self._respect_robots and not self._robots_allowed(url):
            raise FetchError("Blocked by robots.txt", url=url)
        merged_headers = {**DEFAULT_HEADERS, "User-Agent": self._user_agent, **(headers or {})}
        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            self._wait_for_host(url)
            try:
                response = self._client.get(url, headers=merged_headers)
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < self._retries:
                    self._sleep_backoff(attempt)
                    continue
                raise FetchError(f"HTTP request failed: {type(exc).__name__}: {exc}", url=url) from exc

            if response.status_code in RETRY_STATUS_CODES and attempt < self._retries:
                self._sleep_retry_after(response, attempt)
                continue
            if response.status_code >= 400:
                raise FetchError(
                    f"HTTP {response.status_code}",
                    status_code=response.status_code,
                    url=str(response.url),
                )
            content = response.content
            if len(content) > self._max_bytes:
                raise FetchError(
                    f"Response exceeds {self._max_bytes} bytes", status_code=response.status_code, url=str(response.url)
                )
            if response.status_code == 304:
                content = b""
            result = FetchResult(
                url=url,
                final_url=str(response.url),
                status_code=response.status_code,
                content_type=response.headers.get("content-type", ""),
                encoding=response.encoding or "utf-8",
                text=response.text if response.status_code != 304 else "",
                content=content,
                sha256=hashlib.sha256(content).hexdigest(),
                headers={key.lower(): value for key, value in response.headers.items()},
                fetched_at=datetime.now(timezone.utc).isoformat(),
            )
            if save_to is not None:
                _atomic_write_bytes(save_to, content)
            return result
        raise FetchError(f"HTTP request failed after retries: {last_error}", url=url)

    def get_json(self, url: str, *, headers: dict[str, str] | None = None) -> tuple[object, FetchResult]:
        result = self.get(url, headers={"Accept": "application/json", **(headers or {})})
        try:
            return json.loads(result.text), result
        except json.JSONDecodeError as exc:
            raise FetchError(f"Invalid JSON response: {exc}", status_code=result.status_code, url=url) from exc

    def _validate_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise FetchError(f"Only absolute http(s) URLs are allowed: {url}", url=url)

    def _wait_for_host(self, url: str) -> None:
        host = urlparse(url).netloc.lower()
        now = time.monotonic()
        previous = self._last_request.get(host)
        if previous is not None:
            remaining = self._min_interval - (now - previous)
            if remaining > 0:
                time.sleep(remaining)
        self._last_request[host] = time.monotonic()

    def _sleep_backoff(self, attempt: int) -> None:
        time.sleep(min(30.0, self._backoff * (2**attempt)))

    def _sleep_retry_after(self, response: httpx.Response, attempt: int) -> None:
        retry_after = response.headers.get("retry-after")
        seconds: float | None = None
        if retry_after:
            try:
                seconds = float(retry_after)
            except ValueError:
                try:
                    target = parsedate_to_datetime(retry_after)
                    seconds = max(0.0, (target - datetime.now(timezone.utc)).total_seconds())
                except (TypeError, ValueError):
                    seconds = None
        time.sleep(min(30.0, seconds if seconds is not None else self._backoff * (2**attempt)))

    def _robots_allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin in self._robots_cache:
            parser = self._robots_cache[origin]
        else:
            parser = self._load_robots(origin)
            self._robots_cache[origin] = parser
        if parser is None:
            return True
        return parser.can_fetch(self._user_agent, url)

    def _load_robots(self, origin: str) -> RobotFileParser | None:
        try:
            response = self._client.get(
                f"{origin}/robots.txt",
                headers={"User-Agent": self._user_agent, "Accept": "text/plain,*/*"},
            )
        except httpx.HTTPError:
            return None
        if response.status_code >= 400 or not response.text.strip():
            return None
        parser = RobotFileParser()
        parser.parse(response.text.splitlines())
        return parser


def legacy_tls_context() -> ssl.SSLContext:
    """Some Vietnamese government hosts still use a small DH key; lower security level only."""
    context = ssl.create_default_context()
    context.set_ciphers("DEFAULT@SECLEVEL=1")
    legacy_option = getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0)
    if legacy_option:
        context.options |= legacy_option
    return context


def _atomic_write_bytes(path: Path, content: bytes) -> None:
    resolved = path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    temporary = resolved.with_suffix(resolved.suffix + ".tmp")
    temporary.write_bytes(content)
    os.replace(temporary, resolved)


def safe_filename(url: str, *, default: str = "download") -> str:
    """Derive a deterministic, safe filename from the final URL path."""
    path = urlparse(url).path
    name = Path(path).name or default
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-")
    return name or default
