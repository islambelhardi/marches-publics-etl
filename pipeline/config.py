"""Application settings loaded from `.env` via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration loaded from environment variables + `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Data source
    data_source: str = "local"
    decp_local_path: Path = Field(default=Path("data/raw/decp/2026-06-01/decp.json"))
    decp_api_base_url: str = (
        "https://data.gouv.fr/api/1/datasets/donnees-essentielles-commandes-publiques/"
    )

    # SIRENE / INSEE
    insee_api_token: str = ""
    sirene_cache_path: Path = Field(default=Path("data/cache/sirene.db"))

    # API Geo
    geo_api_base_url: str = "https://geo.api.gouv.fr"

    # Warehouse
    duckdb_path: Path = Field(default=Path("data/warehouse.duckdb"))
    decp_start_date: str = "2020-01-01"  # ISO date string

    # Prefect
    prefect_api_url: str = "http://127.0.0.1:4200/api"

    # Logging
    log_level: str = "INFO"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings accessor."""
    return Settings()


__all__ = ["Settings", "get_settings"]
