"""SIRENE (INSEE) company enrichment.

A two-layer implementation:

1. `SireneCache` — SQLite-backed cache of SIRENE lookups, keyed by SIRET.
   Caches both successful lookups (`status='ok'`) and permanent failures
   (`status='not_found'`, `'invalid'`, `'error'`) with a 30-day TTL, so we
   don't repeatedly hit the API for known-bad SIRETs (the DECP data has
   ~600 such SIRETs which would otherwise be refetched on every run).

2. `SireneClient` — async httpx wrapper around the INSEE API
   (`api.insee.fr/entreprises/sirene/V3.11/siret/{siret}`). Includes:

   - OAuth2 Bearer token (from `INSEE_API_TOKEN`)
   - Token-bucket rate limiting at 28 req/min (under the 30 free-tier limit)
   - Exponential backoff on 5xx (1s, 2s, 4s, max 3 retries)
   - Negative cache for 404 / invalid SIRETs

Usage
-----
    cache = SireneCache(Path("data/cache/sirene.db"))
    async with SireneClient(token, cache) as client:
        result = await client.get("73282932000074")
        if result.is_ok:
            print(result.payload["uniteLegale"]["denominationUniteLegale"])
"""

from __future__ import annotations

import asyncio
import sqlite3
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

SIRENE_BASE = "https://api.insee.fr/entreprises/sirene/V3.11"
OK_STATUS = "ok"
NEGATIVE_TTL_DAYS = 30
MAX_RETRIES = 3
RATE_LIMIT_PER_MIN = 28  # conservative under the 30 free-tier limit


@dataclass(frozen=True)
class SireneResult:
    """Result of a SIRENE lookup."""

    siret: str
    is_ok: bool
    status: str  # 'ok' | 'not_found' | 'invalid' | 'error'
    payload: dict[str, Any] | None  # raw JSON response when ok


class SireneCache:
    """SQLite-backed cache with positive + negative entries.

    Schema:
        lookups(
            siret        TEXT PRIMARY KEY,
            status       TEXT NOT NULL,    -- 'ok' | 'not_found' | 'invalid' | 'error'
            payload      TEXT,             -- JSON of the API response (only when ok)
            fetched_at   TEXT NOT NULL,    -- ISO 8601 UTC
            ttl_until    TEXT NOT NULL     -- ISO 8601 UTC; entries past this are stale
        )
    """

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS lookups (
                siret       TEXT PRIMARY KEY,
                status      TEXT NOT NULL,
                payload     TEXT,
                fetched_at  TEXT NOT NULL,
                ttl_until   TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def get(self, siret: str) -> SireneResult | None:
        """Return cached entry if fresh, else None."""
        import orjson

        row = self._conn.execute(
            "SELECT status, payload, ttl_until FROM lookups WHERE siret = ?",
            (siret,),
        ).fetchone()
        if row is None:
            return None
        status, payload, ttl_until = row
        if datetime.now(UTC) > datetime.fromisoformat(ttl_until):
            return None  # expired — caller should refetch
        result_payload = orjson.loads(payload) if payload else None
        return SireneResult(
            siret=siret, is_ok=(status == OK_STATUS), status=status, payload=result_payload
        )

    def put(
        self,
        siret: str,
        status: str,
        payload: dict[str, Any] | None,
        *,
        ttl_days: int = 7,
    ) -> None:
        """Insert or replace a cache entry."""
        import orjson

        now = datetime.now(UTC)
        ttl = now + timedelta(days=ttl_days)
        self._conn.execute(
            """
            INSERT OR REPLACE INTO lookups (siret, status, payload, fetched_at, ttl_until)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                siret,
                status,
                orjson.dumps(payload).decode("utf-8") if payload else None,
                now.isoformat(),
                ttl.isoformat(),
            ),
        )
        self._conn.commit()

    def count(self) -> int:
        row = self._conn.execute("SELECT count(*) FROM lookups").fetchone()
        return int(row[0]) if row else 0

    def close(self) -> None:
        self._conn.close()


class _TokenBucket:
    """Thread-safe (well, asyncio-safe) token bucket for rate limiting."""

    def __init__(self, rate_per_min: int):
        self._interval = 60.0 / rate_per_min
        self._last = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._last + self._interval - now
            if wait > 0:
                await asyncio.sleep(wait)
            self._last = time.monotonic()


class SireneClient:
    """Async SIRENE client with caching, retry, and rate limiting."""

    def __init__(
        self,
        token: str,
        cache: SireneCache,
        *,
        client: httpx.AsyncClient | None = None,
        base_url: str = SIRENE_BASE,
    ):
        if not token:
            raise ValueError("INSEE API token is required for SireneClient")
        self.token = token
        self.cache = cache
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
            timeout=20.0,
        )
        self._owns_client = client is None
        self._bucket = _TokenBucket(RATE_LIMIT_PER_MIN)

    async def __aenter__(self) -> SireneClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def get(self, siret: str) -> SireneResult | None:
        """Look up a SIRET, returning None only if it should be skipped.

        Returns a SireneResult for both successful and failed lookups (the
        caller can distinguish via `.status`). Returns None when the SIRET
        is malformed (whitespace, non-14 digits) — the caller should not
        retry malformed input.
        """
        cleaned = (siret or "").strip()
        if len(cleaned) != 14 or not cleaned.isdigit():
            return None

        cached = self.cache.get(cleaned)
        if cached is not None:
            return cached

        await self._bucket.acquire()

        result = await self._fetch(cleaned)
        if result is None:
            return None

        if result.is_ok:
            self.cache.put(cleaned, OK_STATUS, result.payload, ttl_days=7)
        elif result.status in ("not_found", "invalid"):
            # Permanent failures: cache with long TTL to prevent hammering.
            self.cache.put(cleaned, result.status, None, ttl_days=NEGATIVE_TTL_DAYS)
        else:
            # Transient error: cache briefly so we retry on the next run.
            self.cache.put(cleaned, result.status, None, ttl_days=1)
        return result

    async def _fetch(self, siret: str) -> SireneResult | None:
        url = f"{self.base_url}/siret/{siret}"
        for attempt in range(MAX_RETRIES + 1):
            try:
                resp = await self._client.get(url)
            except httpx.HTTPError:
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(2**attempt)
                    continue
                return SireneResult(siret=siret, is_ok=False, status="error", payload=None)

            if resp.status_code == 200:
                return SireneResult(
                    siret=siret,
                    is_ok=True,
                    status=OK_STATUS,
                    payload=resp.json(),
                )
            if resp.status_code == 404:
                return SireneResult(siret=siret, is_ok=False, status="not_found", payload=None)
            if 500 <= resp.status_code < 600:
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(2**attempt)
                    continue
                return SireneResult(siret=siret, is_ok=False, status="error", payload=None)
            # Other 4xx — treat as invalid (e.g. malformed SIRET that the
            # validator accepted as 14 digits but isn't well-formed).
            return SireneResult(siret=siret, is_ok=False, status="invalid", payload=None)
        return SireneResult(siret=siret, is_ok=False, status="error", payload=None)


@asynccontextmanager
async def sirene_session(token: str, cache_path: Path | str):
    """Convenience: open a cache + client and close both on exit.

    If `token` is empty, yields None (caller should skip enrichment).
    """
    if not token:
        yield None
        return
    cache = SireneCache(cache_path)
    try:
        async with SireneClient(token, cache) as client:
            yield client
    finally:
        cache.close()


async def enrich_siretes(
    client: SireneClient,
    sirets: list[str],
    *,
    concurrency: int = 5,
) -> dict[str, SireneResult]:
    """Look up many SIRETs concurrently; returns dict keyed by SIRET.

    SIRETs that fail to look up are simply absent from the dict.
    """
    sem = asyncio.Semaphore(concurrency)

    async def _one(s: str) -> tuple[str, SireneResult | None]:
        async with sem:
            return s, await client.get(s)

    pairs = await asyncio.gather(*(_one(s) for s in sirets))
    return {s: r for s, r in pairs if r is not None}


__all__ = [
    "SireneCache",
    "SireneClient",
    "SireneResult",
    "sirene_session",
    "enrich_siretes",
]
