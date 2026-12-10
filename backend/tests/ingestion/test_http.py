from pathlib import Path

import httpx
import pytest

from app.ingestion.http import FetchError, PoliteFetcher, legacy_tls_context


def _fetcher(handler, **kwargs) -> PoliteFetcher:
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    return PoliteFetcher(
        client=client,
        min_interval_seconds=0,
        backoff_seconds=0,
        respect_robots=kwargs.pop("respect_robots", False),
        **kwargs,
    )


def test_get_retries_transient_status_then_succeeds() -> None:
    calls = {"page": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["User-Agent"].startswith("HealthNutritionBot-Research/1.0")
        calls["page"] += 1
        if calls["page"] == 1:
            return httpx.Response(503)
        return httpx.Response(200, text="<html>Nội dung</html>")

    result = _fetcher(handler, retries=2).get("https://example.org/page")

    assert result.status_code == 200
    assert "Nội dung" in result.text
    assert calls["page"] == 2
    assert len(result.sha256) == 64


def test_get_honors_retry_after() -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, text="ok")

    assert _fetcher(handler).get("https://example.org/rate").text == "ok"
    assert calls["count"] == 2


def test_get_rejects_non_http_url() -> None:
    with pytest.raises(FetchError):
        _fetcher(lambda request: httpx.Response(200)).get("file:///etc/passwd")


def test_get_respects_robots_disallow() -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\nAllow: /\n")
        return httpx.Response(200, text="secret")

    fetcher = _fetcher(handler, respect_robots=True)
    with pytest.raises(FetchError, match="robots"):
        fetcher.get("https://example.org/private/page")

    assert not any("/private/page" in url for url in requested)


def test_get_allows_when_robots_missing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="ok")

    assert _fetcher(handler, respect_robots=True).get("https://example.org/page").text == "ok"


def test_get_writes_raw_bytes_and_rejects_oversized_response(tmp_path: Path) -> None:
    target = tmp_path / "raw.bin"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 20)

    result = _fetcher(handler).get("https://example.org/file", save_to=target)

    assert target.read_bytes() == b"x" * 20
    assert result.size == 20

    with pytest.raises(FetchError, match="exceeds"):
        _fetcher(handler, max_bytes=10).get("https://example.org/file")


def test_get_json_parses_and_errors_cleanly() -> None:
    def valid(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    payload, result = _fetcher(valid).get_json("https://example.org/api")
    assert payload == {"ok": True}
    assert result.status_code == 200

    def invalid(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json")

    with pytest.raises(FetchError, match="Invalid JSON"):
        _fetcher(invalid).get_json("https://example.org/api")


def test_legacy_tls_context_is_constructible() -> None:
    assert legacy_tls_context() is not None
