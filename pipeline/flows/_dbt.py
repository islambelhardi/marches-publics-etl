"""Shared dbt-build helper used by both full_load and incremental flows.

Extracted to break a circular import: full_load and incremental both want
to call `dbt_run_and_parse` but each also needs the other's FLOW_NAME.
Keeping the helper in its own module lets both flows import it cleanly.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from pipeline.load.duckdb_io import get_connection
from pipeline.logging import get_logger

logger = get_logger("dbt")


def dbt_run_and_parse(run_id: str) -> dict:
    """Run dbt build, then ingest run_results.json into DuckDB.

    Returns a small stats dict (model_count, total_runtime, error_count).
    Failures here are logged but don't fail the overall flow — partial
    rebuilds are still useful for downstream debugging.
    """
    from pipeline.config import get_settings

    settings = get_settings()
    dbt_dir = Path("dbt")
    if not dbt_dir.exists():
        logger.warning("dbt_dir_missing", path=str(dbt_dir))
        return {"ran": False}

    proc = subprocess.run(
        ["dbt", "build", "--profiles-dir", "."],
        cwd=str(dbt_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    logger.info(
        "dbt_build_finished",
        returncode=proc.returncode,
        stdout_tail=proc.stdout[-2000:] if proc.stdout else "",
    )

    run_results_path = dbt_dir / "target" / "run_results.json"
    stats = {"ran": True, "returncode": proc.returncode, "model_count": 0, "total_runtime": 0.0}
    if not run_results_path.exists():
        return stats

    payload = json.loads(run_results_path.read_text(encoding="utf-8"))
    conn = get_connection(settings.duckdb_path)
    try:
        _create_dbt_results_schema(conn)
        rows: list[tuple] = []
        for r in payload.get("results", []):
            timing = r.get("timing") or []
            runtime = sum(t.get("execution_time", 0.0) for t in timing if t.get("completed_at"))
            rows.append(
                (
                    run_id,
                    r.get("unique_id"),
                    r.get("compiled_code") is not None,
                    r.get("status"),
                    runtime,
                    r.get("message"),
                )
            )
            stats["model_count"] += 1
            stats["total_runtime"] += runtime

        if rows:
            conn.execute("DELETE FROM dbt_run_results WHERE run_id = ?", [run_id])
            conn.executemany(
                """
                INSERT INTO dbt_run_results
                    (run_id, unique_id, compiled, status, runtime_s, message)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()
    finally:
        conn.close()

    return stats


def _create_dbt_results_schema(conn) -> None:
    """Create the dbt_run_results table for FR-6.3 lineage tracking."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS dbt_run_results (
            run_id     VARCHAR,
            unique_id  VARCHAR,
            compiled   BOOLEAN,
            status     VARCHAR,
            runtime_s  DOUBLE,
            message    VARCHAR
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_dbt_run_results_run ON dbt_run_results(run_id)"
    )


__all__ = ["dbt_run_and_parse"]