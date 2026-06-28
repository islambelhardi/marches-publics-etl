"""Generate the data quality report (FR-9 deliverable).

Reads `pipeline_runs` + `data_quality_log` from DuckDB and writes a Markdown
summary at `reports/dq_report.md`. Designed to be safe to run repeatedly —
the output file is overwritten with a fresh timestamp.

Run:
    python -m scripts.dq_report
or:
    make dq-report
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import duckdb

from pipeline.config import get_settings

REPORT_PATH = Path("reports/dq_report.md")


def _df(conn, sql: str, params: list | None = None) -> list[tuple]:
    return conn.execute(sql, params or []).fetchall()


def _row_dicts(conn, sql: str, params: list | None = None) -> list[dict]:
    cur = conn.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def render_report() -> str:
    settings = get_settings()
    conn = duckdb.connect(str(settings.duckdb_path), read_only=True)
    try:
        if not _df(conn, "select 1 from main.pipeline_runs limit 1"):
            return _empty_report()
        if not _df(conn, "select 1 from main.data_quality_log limit 1"):
            dq_present = False
        else:
            dq_present = True

        # Overall run summary
        runs = _row_dicts(
            conn,
            """
            SELECT
                count(*)                                        AS total_runs,
                count(*) FILTER (WHERE status = 'success')      AS successful_runs,
                count(*) FILTER (WHERE status = 'failed')       AS failed_runs,
                max(finished_at)                                AS last_run_at,
                sum(coalesce(records_in, 0))                    AS total_records_in,
                sum(coalesce(records_out, 0))                   AS total_records_out,
                sum(coalesce(error_count, 0))                   AS total_errors
            FROM main.pipeline_runs
            """,
        )[0]

        # Per-source validation failures (table is currently one source: DECP).
        # The script is structured so additional sources can be added later.
        sources = []
        if dq_present:
            sources.append({
                "name": "DECP",
                "table": "raw.contracts",
                "summary": _row_dicts(
                    conn,
                    """
                    SELECT
                        count(distinct contract_id)              AS affected_contracts,
                        count(*)                                  AS total_issues
                    FROM main.data_quality_log
                    """,
                )[0],
                "by_field": _row_dicts(
                    conn,
                    """
                    SELECT field_name, failure_reason, count(*) AS occurrences
                    FROM main.data_quality_log
                    GROUP BY field_name, failure_reason
                    ORDER BY occurrences DESC
                    """,
                ),
            })

        # Recent run history (last 10)
        recent = _row_dicts(
            conn,
            """
            SELECT flow_name, started_at, finished_at, records_in,
                   records_out, error_count, status
            FROM main.pipeline_runs
            ORDER BY started_at DESC
            LIMIT 10
            """,
        )

        # Top contracts by issue count (worst offenders).
        worst = _row_dicts(
            conn,
            """
            SELECT contract_id, count(*) AS issue_count
            FROM main.data_quality_log
            GROUP BY contract_id
            ORDER BY issue_count DESC
            LIMIT 10
            """,
        ) if dq_present else []

    finally:
        conn.close()

    return _format_markdown(runs=runs, sources=sources, recent=recent, worst=worst,
                            dq_present=dq_present)


def _empty_report() -> str:
    return (
        "# Data Quality Report\n\n"
        "_No pipeline runs recorded yet. Run `make full-load` to populate "
        "the warehouse and `data_quality_log`._\n"
    )


def _format_markdown(
    *, runs: dict, sources: list[dict], recent: list[dict], worst: list[dict],
    dq_present: bool,
) -> str:
    lines: list[str] = []
    lines.append("# Data Quality Report")
    lines.append("")
    lines.append(f"_Generated at {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}_")
    lines.append("")
    lines.append("## Pipeline runs")
    lines.append("")
    lines.append(f"- Total runs: **{runs['total_runs']:,}**")
    lines.append(f"- Successful: **{runs['successful_runs']:,}**")
    lines.append(f"- Failed: **{runs['failed_runs']:,}**")
    lines.append(f"- Last run at: `{runs['last_run_at']}`")
    lines.append(f"- Total records read: **{runs['total_records_in']:,}**")
    lines.append(f"- Total records written: **{runs['total_records_out']:,}**")
    lines.append(f"- Total errors: **{runs['total_errors']:,}**")
    lines.append("")

    if not dq_present:
        lines.append("## Data quality issues")
        lines.append("")
        lines.append("_No validation issues recorded yet._")
        lines.append("")
        return "\n".join(lines)

    lines.append("## Data quality issues per source")
    lines.append("")
    for src in sources:
        lines.append(f"### {src['name']} (`{src['table']}`)")
        lines.append("")
        s = src["summary"]
        lines.append(
            f"- Affected contracts: **{s['affected_contracts']:,}**"
        )
        lines.append(
            f"- Total validation issues: **{s['total_issues']:,}**"
        )
        lines.append("")
        lines.append("| Field | Failure reason | Occurrences |")
        lines.append("|---|---|---:|")
        for row in src["by_field"]:
            lines.append(
                f"| `{row['field_name']}` | `{row['failure_reason']}` | {row['occurrences']:,} |"
            )
        lines.append("")

    if worst:
        lines.append("## Top 10 contracts with the most issues")
        lines.append("")
        lines.append("| Contract ID | Issues |")
        lines.append("|---|---:|")
        for row in worst:
            lines.append(f"| `{row['contract_id']}` | {row['issue_count']:,} |")
        lines.append("")

    if recent:
        lines.append("## Recent pipeline runs (last 10)")
        lines.append("")
        lines.append("| Flow | Started | Finished | In | Out | Errors | Status |")
        lines.append("|---|---|---|---:|---:|---:|---|")
        for r in recent:
            lines.append(
                f"| `{r['flow_name']}` | {r['started_at']} | {r['finished_at']} | "
                f"{r['records_in'] or 0:,} | {r['records_out'] or 0:,} | "
                f"{r['error_count'] or 0} | **{r['status']}** |"
            )
        lines.append("")

    lines.append("## Reproducibility")
    lines.append("")
    lines.append("Regenerate this report at any time:")
    lines.append("")
    lines.append("```bash")
    lines.append("make dq-report      # or: python -m scripts.dq_report")
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    md = render_report()
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(md, encoding="utf-8")
    print(f"Wrote {REPORT_PATH} ({len(md):,} chars)")


if __name__ == "__main__":
    main()