"""Unit tests for `pipeline.extract.geo`."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from pipeline.extract.geo import _flatten_code_postal, _write_temp, download_geo_reference


class TestFlattenCodePostal:
    def test_list_to_string(self) -> None:
        commune = {"codesPostaux": ["75001", "75002"]}
        _flatten_code_postal(commune)
        assert commune["codePostalPrincipal"] == "75001"
        assert "codesPostaux" not in commune

    def test_empty_list(self) -> None:
        commune = {"codesPostaux": []}
        _flatten_code_postal(commune)
        assert commune["codePostalPrincipal"] is None

    def test_none(self) -> None:
        commune = {"codesPostaux": None}
        _flatten_code_postal(commune)
        assert commune["codePostalPrincipal"] is None

    def test_string_passthrough(self) -> None:
        commune = {"codesPostaux": "75001"}
        _flatten_code_postal(commune)
        assert commune["codePostalPrincipal"] == "75001"

    def test_missing_field(self) -> None:
        commune = {}
        _flatten_code_postal(commune)
        assert commune.get("codePostalPrincipal") is None


class TestWriteTemp:
    def test_writes_json(self, tmp_path: Path) -> None:
        data = [{"a": 1}, {"b": 2}]
        path = _write_temp(data)
        try:
            import orjson

            content = orjson.loads(Path(path).read_bytes())
            assert content == data
        finally:
            Path(path).unlink(missing_ok=True)


class TestDownloadGeoReference:
    @pytest.mark.asyncio
    async def test_full_flow(self, tmp_path: Path) -> None:
        """End-to-end: mocked HTTP responses, verify parquet output."""
        # Mock HTTP responses
        communes = [
            {
                "code": "75001",
                "nom": "Paris 1",
                "codeDepartement": "75",
                "codeRegion": "11",
                "population": 17000,
                "codesPostaux": ["75001"],
            },
            {
                "code": "13001",
                "nom": "Marseille 1",
                "codeDepartement": "13",
                "codeRegion": "93",
                "population": 50000,
                "codesPostaux": ["13001"],
            },
        ]
        departements = [
            {"code": "75", "nom": "Paris", "codeRegion": "11"},
            {"code": "13", "nom": "Bouches-du-Rhône", "codeRegion": "93"},
        ]
        regions = [
            {"code": "11", "nom": "Île-de-France"},
            {"code": "93", "nom": "Provence-Alpes-Côte d'Azur"},
        ]

        mock_client = AsyncMock()
        mock_resp = AsyncMock()
        mock_resp.json = lambda: communes
        mock_resp.raise_for_status = lambda: None

        mock_resp_dep = AsyncMock()
        mock_resp_dep.json = lambda: departements
        mock_resp_dep.raise_for_status = lambda: None

        mock_resp_reg = AsyncMock()
        mock_resp_reg.json = lambda: regions
        mock_resp_reg.raise_for_status = lambda: None

        # asyncio.gather runs them concurrently, so we need to return the right one for each
        async def gather_side(*coros):
            return [await c for c in coros]

        with (
            patch("pipeline.extract.geo.asyncio.gather", new=gather_side),
            patch("httpx.AsyncClient") as MockClient,
        ):
            instance = MockClient.return_value
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=None)
            instance.get = AsyncMock(side_effect=[mock_resp, mock_resp_dep, mock_resp_reg])

            counts = await download_geo_reference(
                "https://geo.api.gouv.fr",
                tmp_path,
            )

        assert counts == {"communes": 2, "departements": 2, "regions": 2}
        assert (tmp_path / "communes.parquet").exists()
        assert (tmp_path / "departements.parquet").exists()
        assert (tmp_path / "regions.parquet").exists()
