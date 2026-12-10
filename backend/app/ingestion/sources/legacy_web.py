"""Helpers for Vietnamese government sites with legacy TLS parameters."""

from __future__ import annotations

import httpx

from app.ingestion.http import DEFAULT_HEADERS, PoliteFetcher, legacy_tls_context


def build_legacy_fetcher() -> PoliteFetcher:
    """Verified TLS with a lower security level; certificate checks stay enabled."""
    client = httpx.Client(
        follow_redirects=True,
        timeout=30,
        headers=DEFAULT_HEADERS,
        verify=legacy_tls_context(),
    )
    return PoliteFetcher(client=client, min_interval_seconds=1.0)
