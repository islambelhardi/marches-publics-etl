"""Unit tests for `pipeline.extract.sirene` — cache and client behavior."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx

from pipeline.extract.sirene import (
    SireneCache,
    SireneClient,
    enrich_siretes,
    sirene_session,
)


class TestSireneCache:
    def test_put_and_get(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            cache.put("12345678901234", "ok", {"data": "value"}, ttl_days=1)
            result = cache.get("12345678901234")
            assert result is not None
            assert result.is_ok
            assert result.status == "ok"
            assert result.payload == {"data": "value"}
        finally:
            cache.close()

    def test_get_missing(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            assert cache.get("99999999999999") is None
        finally:
            cache.close()

    def test_negative_cache(self, tmp_path: Path) -> None:
        """Permanent failures (not_found, invalid) are cached with long TTL."""
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            cache.put("12345678901234", "not_found", None, ttl_days=30)
            result = cache.get("12345678901234")
            assert result is not None
            assert result.is_ok is False
            assert result.status == "not_found"
            assert result.payload is None
        finally:
            cache.close()

    def test_expired_returns_none(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            # Insert directly with past ttl
            cache._conn.execute(
                """INSERT INTO lookups (siret, status, payload, fetched_at, ttl_until)
                   VALUES (?, 'ok', ?, ?, ?)""",
                (
                    "12345678901234",
                    '{"x": 1}',
                    (datetime.now(UTC) - timedelta(days=10)).isoformat(),
                    (datetime.now(UTC) - timedelta(days=1)).isoformat(),
                ),
            )
            cache._conn.commit()
            assert cache.get("12345678901234") is None
        finally:
            cache.close()

    def test_replace_existing(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            cache.put("12345678901234", "error", None, ttl_days=1)
            cache.put("12345678901234", "ok", {"fixed": True}, ttl_days=1)
            result = cache.get("12345678901234")
            assert result is not None
            assert result.status == "ok"
            assert result.payload == {"fixed": True}
        finally:
            cache.close()

    def test_count(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            assert cache.count() == 0
            cache.put("11111111111111", "ok", {}, ttl_days=1)
            cache.put("22222222222222", "ok", {}, ttl_days=1)
            assert cache.count() == 2
        finally:
            cache.close()


class TestSireneSession:
    @pytest.mark.asyncio
    async def test_yields_none_when_no_token(self, tmp_path: Path) -> None:
        async with sirene_session("", tmp_path / "sirene.db") as client:
            assert client is None

    @pytest.mark.asyncio
    async def test_yields_client_with_token(self, tmp_path: Path) -> None:
        async with sirene_session("test-token", tmp_path / "sirene.db") as client:
            assert client is not None
            assert isinstance(client, SireneClient)


class TestSireneClient:
    @pytest.mark.asyncio
    async def test_constructor_requires_token(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        with pytest.raises(ValueError, match="token is required"):
            SireneClient("", cache)

    @pytest.mark.asyncio
    async def test_get_skips_malformed_siret(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            async with SireneClient("test-token", cache) as client:
                # Too short
                assert await client.get("123") is None
                # Non-numeric
                assert await client.get("FR079") is None
                # Whitespace-only after strip
                assert await client.get("   ") is None
                # Empty
                assert await client.get("") is None
        finally:
            cache.close()

    @pytest.mark.asyncio
    async def test_successful_lookup(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            with respx.mock(base_url="https://api.insee.fr/entreprises/sirene/V3.11") as mock:
                mock.get("/siret/12345678901234").respond(
                    200, json={"etablissement": {"siret": "12345678901234"}}
                )
                async with SireneClient("test-token", cache) as client:
                    result = await client.get("12345678901234")
                    assert result is not None
                    assert result.is_ok
                    assert result.status == "ok"
                    assert result.payload == {"etablissement": {"siret": "12345678901234"}}
        finally:
            cache.close()

    @pytest.mark.asyncio
    async def test_404_negative_cached(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            with respx.mock(base_url="https://api.insee.fr/entreprises/sirene/V3.11") as mock:
                mock.get("/siret/12345678901234").respond(404)
                async with SireneClient("test-token", cache) as client:
                    result = await client.get("12345678901234")
                    assert result is not None
                    assert result.is_ok is False
                    assert result.status == "not_found"
                    # Cached for 30 days
                    cached = cache.get("12345678901234")
                    assert cached is not None
                    assert cached.status == "not_found"
        finally:
            cache.close()

    @pytest.mark.asyncio
    async def test_500_retries_then_fails(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            with respx.mock(base_url="https://api.insee.fr/entreprises/sirene/V3.11") as mock:
                mock.get("/siret/12345678901234").respond(500)
                async with SireneClient("test-token", cache) as client:
                    result = await client.get("12345678901234")
                    assert result is not None
                    assert result.is_ok is False
                    assert result.status == "error"
                    # 1 + 3 retries = 4 calls total
                    assert mock.calls.call_count == 4
        finally:
            cache.close()

    @pytest.mark.asyncio
    async def test_500_then_200_recovers(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            with respx.mock(base_url="https://api.insee.fr/entreprises/sirene/V3.11") as mock:
                route = mock.get("/siret/12345678901234").mock(
                    side_effect=[
                        httpx.Response(500),
                        httpx.Response(200, json={"ok": True}),
                    ]
                )
                async with SireneClient("test-token", cache) as client:
                    result = await client.get("12345678901234")
                    assert result is not None
                    assert result.is_ok
                    assert route.call_count == 2
        finally:
            cache.close()

    @pytest.mark.asyncio
    async def test_cache_hit_no_http_call(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            cache.put("12345678901234", "ok", {"cached": True}, ttl_days=1)
            with respx.mock(
                base_url="https://api.insee.fr/entreprises/sirene/V3.11",
                assert_all_called=False,
            ):
                async with SireneClient("test-token", cache) as client:
                    result = await client.get("12345678901234")
                    assert result is not None
                    assert result.is_ok
                    # Cached value takes precedence (no HTTP call)
                    assert result.payload == {"cached": True}
        finally:
            cache.close()


class TestEnrichSiretes:
    @pytest.mark.asyncio
    async def test_concurrent_lookups(self, tmp_path: Path) -> None:
        cache = SireneCache(tmp_path / "sirene.db")
        try:
            with respx.mock(base_url="https://api.insee.fr/entreprises/sirene/V3.11") as mock:
                mock.get("/siret/11111111111111").respond(200, json={"siret": "11111111111111"})
                mock.get("/siret/22222222222222").respond(404)
                mock.get("/siret/33333333333333").respond(200, json={"siret": "33333333333333"})

                async with SireneClient("test-token", cache) as client:
                    results = await enrich_siretes(
                        client,
                        ["11111111111111", "22222222222222", "33333333333333"],
                        concurrency=2,
                    )

                # Both ok SIRETs come back
                assert "11111111111111" in results
                assert "33333333333333" in results
                # 404 SIRET still returned with is_ok=False
                assert "22222222222222" in results
                assert results["22222222222222"].status == "not_found"
        finally:
            cache.close()
