"""Incremental Prefect flow: re-runs extraction since the last successful run.

Phase 3 (FR-EX-02): on each invocation, read the most recent
`pipeline_runs.finished_at` for `marches-publics-full-load` (status='success')
and pass it as `since=` to the extractor. The ingest is idempotent because
`raw.contracts` is keyed on `contract_id` and uses `INSERT OR REPLACE`.

The flow then rebuilds the dbt staging + mart models and parses
`dbt run_results.json` into a `dbt_run_results` table for lineage (FR-6.3).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from prefect import flow, task

from pipeline.config import get_settings
from pipeline.flows._dbt import dbt_run_and_parse
from pipeline.flows.full_load import FLOW_NAME as FULL_LOAD_FLOW_NAME
from pipeline.flows.full_load import extract_validate_load
from pipeline.load.duckdb_io import get_connection
from pipeline.logging import configure_logging, get_logger
from pipeline.observability.run_log import (
    create_observability_schema,
    finish_run,
    start_run,
)

logger = get_logger("incremental")
FLOW_NAME = "marches-publics-incremental"


def last_success_at(flow_name: str = FULL_LOAD_FLOW_NAME) -> datetime | None:
    """Public helper: finished_at of the most recent successful run, or None.

    Used by `resolve_since` and exposed for unit tests.
    """
    settings = get_settings()
    conn = get_connection(settings.duckdb_path)
    try:
        create_observability_schema(conn)
        row = conn.execute(
            """
            SELECT finished_at
            FROM pipeline_runs
            WHERE flow_name = ? AND status = 'success' AND finished_at IS NOT NULL
            ORDER BY finished_at DESC
            LIMIT 1
            """,
            [flow_name],
        ).fetchone()
        return row[0] if row else None
    finally:
        conn.close()


@task(name="resolve-since")
def resolve_since() -> datetime | None:
    """Resolve the `since` watermark for this run."""
    last = last_success_at()
    if last is None:
        logger.warning("no_previous_successful_run", flow=FULL_LOAD_FLOW_NAME)
        return None
    # Subtract 1 hour to absorb clock skew and DECP publication latency.
    since = last - timedelta(hours=1)
    logger.info("incremental_since_resolved", since=since.isoformat())
    return since


@task(name="finalize-run")
def finalize_run(run_id: str, stats: dict, dbt_stats: dict) -> dict:
    """Update pipeline_runs with the final aggregate stats."""
    settings = get_settings()
    conn = get_connection(settings.duckdb_path)
    try:
        finish_run(
            conn,
            run_id=run_id,
            records_in=stats.get("records_in", 0),
            records_out=stats.get("records_out", 0),
            error_count=stats.get("error_count", 0),
            status="success",
        )
        conn.commit()
    finally:
        conn.close()
    return {**stats, "dbt": dbt_stats}


@flow(name="marches-publics-incremental")
def incremental_flow() -> dict:
    """Daily incremental flow: pull only new records since last successful run,
    then rebuild dbt models.
    """
    configure_logging(level=get_settings().log_level)
    settings = get_settings()
    settings.duckdb_path.parent.mkdir(parents=True, exist_ok=True)

    run_id = str(uuid.uuid4())

    # Register the run up-front so it's visible in DuckDB even if extraction fails.
    conn = get_connection(settings.duckdb_path)
    try:
        create_observability_schema(conn)
        start_run(conn, run_id=run_id, flow_name=FLOW_NAME)
        conn.commit()
    finally:
        conn.close()

    since = resolve_since()
    stats = extract_validate_load(since=since, run_id=run_id)
    dbt_stats = dbt_run_and_parse(run_id=run_id)
    return finalize_run(run_id=run_id, stats=stats, dbt_stats=dbt_stats)


if __name__ == "__main__":
    incremental_flow()