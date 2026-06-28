"""DecpApiSource — stub for the data.gouv.fr DECP API.

Full implementation deferred until government approval is granted.
When implemented, this class will:

1. Call `GET {base_url}/donnees-essentielles-commandes-publiques/` to list
   publisher resources.
2. For each publisher, fetch its JSON file (paginated if necessary).
3. Stream records in batches with optional `since` filter.

The interface contract (DataSource) is identical to LocalFileSource so the
flow code never needs to change.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

from pipeline.extract.decp import RawContract
from pipeline.sources.base import DataSource


class DecpApiSource(DataSource):
    """Stub implementation. Real logic deferred until gov approval."""

    def __init__(self, base_url: str, auth_token: str | None = None):
        self.base_url = base_url
        self.auth_token = auth_token

    def contracts(
        self,
        since: date | None = None,
        until: date | None = None,
        batch_size: int = 5_000,
    ) -> Iterator[list[RawContract]]:
        raise NotImplementedError(
            "DecpApiSource is a stub. Use LocalFileSource until DECP API access is approved."
        )

    def name(self) -> str:
        return "decp-api"

    def supports_incremental(self) -> bool:
        return True


__all__ = ["DecpApiSource"]
