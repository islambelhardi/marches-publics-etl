"""Factory: build the appropriate DataSource from settings + env."""

from __future__ import annotations

from pipeline.config import Settings, get_settings
from pipeline.sources.base import DataSource
from pipeline.sources.decp_api import DecpApiSource
from pipeline.sources.local_file import LocalFileSource


def build_source(settings: Settings | None = None) -> DataSource:
    """Build a DataSource based on the `DATA_SOURCE` env var.

    - `local`     → LocalFileSource reading DECP_LOCAL_PATH
    - `decp_api`  → DecpApiSource (stub until approval)
    """
    settings = settings or get_settings()
    if settings.data_source == "local":
        return LocalFileSource(settings.decp_local_path)
    if settings.data_source == "decp_api":
        return DecpApiSource(
            base_url=settings.decp_api_base_url,
            auth_token=None,  # populated in Phase 2
        )
    raise ValueError(
        f"Unknown DATA_SOURCE={settings.data_source!r}. Expected 'local' or 'decp_api'."
    )


__all__ = ["build_source"]
