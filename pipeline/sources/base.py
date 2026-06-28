"""DataSource abstract interface — the keystone of the extractor layer.

Every downstream component (validators, transformers, loaders, flows) consumes
`RawContract` objects produced by a `DataSource`. By abstracting the data
acquisition behind this interface, we can:

1. Run against the local `decp-2026-06.json` file today (no API approval needed).
2. Swap in a real `DecpApiSource` once government approval arrives — without
   touching any downstream code.

Implementations MUST yield records sorted by `date_notification` ascending when
`since` is provided, so incremental runs process records in order.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from datetime import date

from pipeline.extract.decp import RawContract  # re-exported via sources/__init__.py


class DataSource(ABC):
    """Iterator-style contract acquisition.

    Methods
    -------
    contracts(since, until, batch_size)
        Yield lists of `RawContract` up to `batch_size` items each. `since` and
        `until` filter by `date_notification` (inclusive lower, exclusive upper).
    name()
        A short identifier for logging (e.g. "local:decp.json", "decp-api").
    supports_incremental()
        Whether this source can efficiently serve `since`-filtered queries.
    """

    @abstractmethod
    def contracts(
        self,
        since: date | None = None,
        until: date | None = None,
        batch_size: int = 5_000,
    ) -> Iterator[list[RawContract]]:
        """Yield batches of `RawContract`."""

    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def supports_incremental(self) -> bool: ...


__all__ = ["DataSource", "RawContract"]
