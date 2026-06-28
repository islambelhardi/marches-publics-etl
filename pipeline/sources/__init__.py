"""Data sources: pluggable acquisition layer for DECP records."""

from pipeline.sources.base import DataSource, RawContract  # noqa: F401
from pipeline.sources.factory import build_source

__all__ = ["DataSource", "RawContract", "build_source"]
