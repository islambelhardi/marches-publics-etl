"""Unit tests for the DataSource interface and its implementations."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from pipeline.sources.base import DataSource
from pipeline.sources.local_file import LocalFileSource


class TestLocalFileSource:
    def test_loads_file(self, sample_decp_path: Path) -> None:
        source = LocalFileSource(sample_decp_path)
        assert source.name() == f"local:{sample_decp_path.name}"
        assert source.supports_incremental() is True

    def test_yields_batches(self, sample_decp_path: Path) -> None:
        source = LocalFileSource(sample_decp_path)
        batches = list(source.contracts(batch_size=50))
        assert len(batches) > 0
        total = sum(len(b) for b in batches)
        assert total > 0

    def test_all_contracts_parsed(self, sample_decp_path: Path) -> None:
        source = LocalFileSource(sample_decp_path)
        all_contracts = [c for batch in source.contracts(batch_size=100) for c in batch]
        assert all(isinstance(c.contract_id, str) for c in all_contracts)
        assert all(len(c.titulaires) >= 0 for c in all_contracts)

    def test_date_filter(self, sample_decp_path: Path) -> None:
        source = LocalFileSource(sample_decp_path)
        # Filter for contracts in 2026 only.
        all_in_2026 = [
            c for batch in source.contracts(since=date(2026, 1, 1), batch_size=100) for c in batch
        ]
        assert all(
            c.date_notification is None or c.date_notification >= date(2026, 1, 1)
            for c in all_in_2026
        )

    def test_missing_file_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            LocalFileSource(tmp_path / "does-not-exist.json")


class TestDataSourceInterface:
    """LocalFileSource satisfies the DataSource ABC."""

    def test_is_data_source(self, sample_decp_path: Path) -> None:
        source = LocalFileSource(sample_decp_path)
        assert isinstance(source, DataSource)

    def test_has_required_methods(self, sample_decp_path: Path) -> None:
        source = LocalFileSource(sample_decp_path)
        assert callable(source.contracts)
        assert callable(source.name)
        assert callable(source.supports_incremental)
