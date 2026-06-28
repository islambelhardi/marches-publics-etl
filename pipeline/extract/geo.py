"""Geo reference loader — one-shot download from `geo.api.gouv.fr`.

The reference data (communes → départements → régions) is small enough to
download once and store as Parquet for fast joins downstream. The API is
public, unauthenticated, and has no documented rate limit.

Endpoints used:
- GET /communes         (~35,000 rows)
- GET /departements     (~101 rows)
- GET /regions          (~18 rows)

Output: `data/reference/{communes,departements,regions}.parquet`.

The geo API supports `?limit=N` up to 50,000 in a single response. For our
~35K communes, one request is enough — no pagination needed.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

import duckdb
import httpx
import orjson


def _base_url(settings_base: str) -> str:
    return settings_base.rstrip("/")


def _write_temp(data: list[dict]) -> str:
    """Write a JSON array to a tempfile and return the path."""
    f = tempfile.NamedTemporaryFile(
        mode="wb", suffix=".json", delete=False, dir=tempfile.gettempdir()
    )
    f.write(orjson.dumps(data))
    f.close()
    return f.name


def _flatten_code_postal(commune: dict) -> None:
    """Replace the (sometimes-list) `codesPostaux` field with a single string.

    The geo API returns `codesPostaux` as either a list of strings or a single
    string. We normalize to `codePostalPrincipal` for downstream joins.
    """
    cp = commune.get("codesPostaux")
    if isinstance(cp, list):
        commune["codePostalPrincipal"] = cp[0] if cp else None
    elif cp is None:
        commune["codePostalPrincipal"] = None
    else:
        commune["codePostalPrincipal"] = cp
    commune.pop("codesPostaux", None)


async def download_geo_reference(
    base_url: str,
    out_dir: Path | str,
    *,
    page_size: int = 50_000,
) -> dict[str, int]:
    """Download all three reference tables and write them as Parquet.

    Returns a dict with the row count per table.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    base = _base_url(base_url)

    async with httpx.AsyncClient(timeout=60.0) as client:
        communes_resp, departements_resp, regions_resp = await asyncio.gather(
            client.get(f"{base}/communes", params={"limit": page_size}),
            client.get(f"{base}/departements"),
            client.get(f"{base}/regions"),
        )
        communes_resp.raise_for_status()
        departements_resp.raise_for_status()
        regions_resp.raise_for_status()

    communes = communes_resp.json()
    departements = departements_resp.json()
    regions = regions_resp.json()

    counts = {
        "communes": len(communes),
        "departements": len(departements),
        "regions": len(regions),
    }

    # Pre-process communes to flatten codesPostaux.
    for c in communes:
        _flatten_code_postal(c)

    communes_path = _write_temp(communes)
    departements_path = _write_temp(departements)
    regions_path = _write_temp(regions)

    con = duckdb.connect(":memory:")
    try:
        con.execute("INSTALL json; LOAD json")

        con.execute(
            f"CREATE TABLE communes AS SELECT * FROM read_json_auto('{communes_path}', format='array')"
        )
        con.execute(f"COPY communes TO '{out / 'communes.parquet'}' (FORMAT PARQUET)")

        con.execute(
            f"CREATE TABLE departements AS SELECT * FROM read_json_auto('{departements_path}', format='array')"
        )
        con.execute(f"COPY departements TO '{out / 'departements.parquet'}' (FORMAT PARQUET)")

        con.execute(
            f"CREATE TABLE regions AS SELECT * FROM read_json_auto('{regions_path}', format='array')"
        )
        con.execute(f"COPY regions TO '{out / 'regions.parquet'}' (FORMAT PARQUET)")
    finally:
        con.close()

    for p in (communes_path, departements_path, regions_path):
        Path(p).unlink(missing_ok=True)

    return counts


def main() -> None:
    """CLI entry: `python -m pipeline.extract.geo`."""
    from pipeline.config import get_settings

    settings = get_settings()
    out_dir = Path("data/reference")
    counts = asyncio.run(download_geo_reference(settings.geo_api_base_url, out_dir))
    for name, n in counts.items():
        print(f"  {name}: {n:,} rows -> {out_dir / (name + '.parquet')}")
    print("Done.")


if __name__ == "__main__":
    sys.exit(main())
