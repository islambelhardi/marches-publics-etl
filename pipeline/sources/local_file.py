"""LocalFileSource — reads DECP JSON from a file on disk.

Uses `orjson` for ~5–10× faster parsing than the stdlib on the 115 MB snapshot.
The file is loaded once per call to `contracts()`; for incremental runs the
in-memory dict is reused for filtering by date.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import orjson

from pipeline.extract.decp import RawContract, parse_decp_record
from pipeline.sources.base import DataSource


class LocalFileSource(DataSource):
    """Reads a single DECP-format JSON file from disk.

    Expects the structure:
        {"marches": {"marche": [...], "contrat-concession": [...]}}
    """

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"DECP file not found: {self.path}")

    def contracts(
        self,
        since: date | None = None,
        until: date | None = None,
        batch_size: int = 5_000,
    ) -> Iterator[list[RawContract]]:
        data = orjson.loads(self.path.read_bytes())
        marches_root = data.get("marches") or {}
        records = list(marches_root.get("marche") or [])
        records.extend(marches_root.get("contrat-concession") or [])

        # Sort ascending by date_notification (None last) for stable incremental order.
        records.sort(key=_sort_key)

        # Apply date filters.
        def _in_range(d: date | None) -> bool:
            return not (
                (since is not None and (d is None or d < since))
                or (until is not None and (d is None or d >= until))
            )

        batch: list[RawContract] = []
        for raw in records:
            parsed = parse_decp_record(raw)
            if not _in_range(parsed.date_notification):
                continue
            batch.append(parsed)
            if len(batch) >= batch_size:
                yield batch
                batch = []
        if batch:
            yield batch

    def name(self) -> str:
        return f"local:{self.path.name}"

    def supports_incremental(self) -> bool:
        # We support filtering, but the full file is loaded each call. That's
        # fine for monthly snapshots; for full historical archives, the API
        # source should be used instead.
        return True


def _sort_key(raw: dict) -> tuple[int, str]:
    """Sort key: push None/empty dates last, then by ISO string."""
    d = raw.get("dateNotification") or ""
    if not d:
        return (1, "")
    return (0, d)


__all__ = ["LocalFileSource"]
