"""Pipeline run + data quality logging.

Two DuckDB tables managed by this module:

- `pipeline_runs` — one row per flow run (started_at, finished_at,
  records_in/out, error_count, status, run_id).
- `data_quality_log` — one row per per-record validation failure
  (siret_invalid, cpv_normalized, amount cents_converted, date_substituted,
  etc.). Includes `run_id` so failures are traceable to the run that produced them.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import duckdb


def create_observability_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create `pipeline_runs` and `data_quality_log` tables if missing."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS pipeline_runs (
            run_id        VARCHAR PRIMARY KEY,
            flow_name     VARCHAR,
            started_at    TIMESTAMP,
            finished_at   TIMESTAMP,
            records_in    INTEGER,
            records_out   INTEGER,
            error_count   INTEGER,
            status        VARCHAR
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_pipeline_runs_started ON pipeline_runs(started_at)"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS data_quality_log (
            id              BIGINT PRIMARY KEY,
            run_id          VARCHAR,
            contract_id     VARCHAR,
            field_name      VARCHAR,
            original_value  VARCHAR,
            failure_reason  VARCHAR,
            logged_at       TIMESTAMP DEFAULT current_timestamp
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_dq_log_run ON data_quality_log(run_id)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_dq_log_field_reason ON data_quality_log(field_name, failure_reason)"
    )


def start_run(
    conn: duckdb.DuckDBPyConnection,
    *,
    run_id: str,
    flow_name: str,
    started_at: datetime | None = None,
) -> None:
    """Insert a `pipeline_runs` row with status='running'."""
    conn.execute(
        """
        INSERT INTO pipeline_runs (run_id, flow_name, started_at, status)
        VALUES (?, ?, ?, 'running')
        ON CONFLICT (run_id) DO UPDATE SET
            started_at = excluded.started_at,
            status = 'running'
        """,
        [run_id, flow_name, started_at or datetime.utcnow()],
    )


def finish_run(
    conn: duckdb.DuckDBPyConnection,
    *,
    run_id: str,
    records_in: int,
    records_out: int,
    error_count: int,
    status: str = "success",
    finished_at: datetime | None = None,
) -> None:
    """Update the run row with final stats."""
    conn.execute(
        """
        UPDATE pipeline_runs
        SET finished_at = ?,
            records_in = ?,
            records_out = ?,
            error_count = ?,
            status = ?
        WHERE run_id = ?
        """,
        [finished_at or datetime.utcnow(), records_in, records_out, error_count, status, run_id],
    )


def log_quality_issues(
    conn: duckdb.DuckDBPyConnection,
    rows: Iterable[dict[str, Any]],
    *,
    run_id: str,
) -> int:
    """Insert one `data_quality_log` row per issue, returning the count written.

    Each input row is the dict produced by `pipeline.load.duckdb_io.validate_record`.
    We emit a row for every non-null `*_reason` value.
    """
    issues: list[tuple] = []
    counter = _next_log_id(conn)

    issue_fields = (
        ("primary_supplier_siret", "primary_supplier_reason", "acheteur_id_or_supplier_siret"),
        ("cpv_code", "cpv_reason", "cpv"),
        ("montant_normalized", "montant_reason", "montant"),
        ("date_notification", "date_reason", "date"),
    )

    for row in rows:
        cid = row.get("contract_id")
        for value_field, reason_field, _label in issue_fields:
            reason = row.get(reason_field)
            if not reason:
                continue
            original_value = row.get(value_field)
            if isinstance(original_value, (list, dict)):
                original_value = json.dumps(original_value, ensure_ascii=False)
            issues.append((counter, run_id, cid, value_field, str(original_value), reason))
            counter += 1

    if issues:
        conn.executemany(
            """
            INSERT INTO data_quality_log
                (id, run_id, contract_id, field_name, original_value, failure_reason)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            issues,
        )

    return len(issues)


def _next_log_id(conn: duckdb.DuckDBPyConnection) -> int:
    """Compute the next BIGINT id for data_quality_log."""
    row = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM data_quality_log").fetchone()
    return int(row[0]) if row else 1


__all__ = [
    "create_observability_schema",
    "start_run",
    "finish_run",
    "log_quality_issues",
]
