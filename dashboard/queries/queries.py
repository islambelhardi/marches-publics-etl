"""Centralised DuckDB query helpers used by every dashboard page.

All queries return `polars.DataFrame` so the dashboard can render efficiently.
We open the DuckDB file read-only here; the connection is short-lived per
query call. For a single-process Streamlit app that's plenty fast — DuckDB
is in-process and reads from a local file.
"""

from __future__ import annotations

import duckdb
import polars as pl

from pipeline.config import get_settings


# ---------------------------------------------------------------------------
# Connection helpers
# ---------------------------------------------------------------------------

def get_connection(read_only: bool = True) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection to the configured warehouse."""
    settings = get_settings()
    return duckdb.connect(str(settings.duckdb_path), read_only=read_only)


def table_exists(conn: duckdb.DuckDBPyConnection, table: str) -> bool:
    """Check whether a fully-qualified table exists in the current catalog."""
    schema, name = table.split(".", 1) if "." in table else ("main", table)
    row = conn.execute(
        """
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = ? AND table_name = ?
        LIMIT 1
        """,
        [schema, name],
    ).fetchone()
    return row is not None


def list_tables(conn: duckdb.DuckDBPyConnection) -> list[str]:
    """Return all fully-qualified table names in non-system schemas."""
    rows = conn.execute(
        """
        SELECT table_schema || '.' || table_name AS fqtn
        FROM information_schema.tables
        WHERE table_schema NOT IN ('information_schema', 'pg_catalog')
        ORDER BY 1
        """
    ).fetchall()
    return [r[0] for r in rows]


# ---------------------------------------------------------------------------
# KPI queries (FR-DA-05)
# ---------------------------------------------------------------------------

def kpi_overall() -> dict[str, int | float]:
    """Overall KPIs across the whole warehouse.

    Returns dict with: total_contracts, total_value_eur, unique_suppliers,
    unique_buyers. Returns zeros when mart tables are missing.
    """
    conn = get_connection()
    try:
        if not table_exists(conn, "main_staging.stg_contracts"):
            return {"total_contracts": 0, "total_value_eur": 0.0,
                    "unique_suppliers": 0, "unique_buyers": 0}
        row = conn.execute(
            """
            SELECT
                count(*)                                        AS total_contracts,
                coalesce(sum(amount_eur), 0)                    AS total_value_eur,
                count(distinct supplier_siret)                  AS unique_suppliers,
                count(distinct buyer_siret)                     AS unique_buyers
            FROM main_staging.stg_contracts
            WHERE amount_eur IS NOT NULL
            """
        ).fetchone()
        return {
            "total_contracts": int(row[0] or 0),
            "total_value_eur": float(row[1] or 0),
            "unique_suppliers": int(row[2] or 0),
            "unique_buyers": int(row[3] or 0),
        }
    finally:
        conn.close()


def kpi_filtered(
    *,
    years: list[int] | None = None,
    cpv_section: str | None = None,
    department_code: str | None = None,
) -> dict[str, int | float]:
    """Filtered KPI variant used by page-level filters."""
    conn = get_connection()
    try:
        if not table_exists(conn, "main_staging.stg_contracts"):
            return {"total_contracts": 0, "total_value_eur": 0.0,
                    "unique_suppliers": 0, "unique_buyers": 0}

        where: list[str] = ["amount_eur IS NOT NULL"]
        params: list = []
        if years:
            placeholders = ",".join("?" for _ in years)
            where.append(f"notification_year IN ({placeholders})")
            params.extend(years)
        if cpv_section:
            where.append("substr(cpv_code, 1, 2) = ?")
            params.append(cpv_section)
        if department_code:
            where.append(
                "buyer_siret IN (SELECT buyer_siret FROM main_staging.stg_buyers WHERE department_code = ?)"
            )
            params.append(department_code)

        sql = f"""
            SELECT
                count(*)                                        AS total_contracts,
                coalesce(sum(amount_eur), 0)                    AS total_value_eur,
                count(distinct supplier_siret)                  AS unique_suppliers,
                count(distinct buyer_siret)                     AS unique_buyers
            FROM main_staging.stg_contracts
            WHERE {' AND '.join(where)}
        """
        row = conn.execute(sql, params).fetchone()
        return {
            "total_contracts": int(row[0] or 0),
            "total_value_eur": float(row[1] or 0),
            "unique_suppliers": int(row[2] or 0),
            "unique_buyers": int(row[3] or 0),
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Department / map data (FR-DA-01)
# ---------------------------------------------------------------------------

def department_totals(year: int | None = None) -> pl.DataFrame:
    """Total contract value aggregated by buyer département."""
    conn = get_connection()
    try:
        if not table_exists(conn, "main_staging.stg_contracts"):
            return pl.DataFrame(schema={
                "department_code": pl.Utf8,
                "total_value_eur": pl.Float64,
                "contract_count": pl.Int64,
            })

        where = ["amount_eur IS NOT NULL", "b.department_code IS NOT NULL"]
        params: list = []
        if year is not None:
            where.append("c.notification_year = ?")
            params.append(year)

        sql = f"""
            SELECT
                b.department_code,
                sum(c.amount_eur)              AS total_value_eur,
                count(*)                       AS contract_count
            FROM main_staging.stg_contracts c
            JOIN main_staging.stg_buyers b ON c.buyer_siret = b.buyer_siret
            WHERE {' AND '.join(where)}
            GROUP BY b.department_code
            ORDER BY total_value_eur DESC
        """
        return conn.execute(sql, params).pl()
    finally:
        conn.close()


def top_supplier_by_department(limit_per_dept: int = 1) -> pl.DataFrame:
    """Top supplier per buyer département (for hover tooltip)."""
    conn = get_connection()
    try:
        if not table_exists(conn, "main_staging.stg_contracts"):
            return pl.DataFrame(schema={
                "department_code": pl.Utf8,
                "supplier_legal_name": pl.Utf8,
                "supplier_total_eur": pl.Float64,
            })

        sql = """
            WITH ranked AS (
                SELECT
                    b.department_code,
                    coalesce(s.legal_name, 'Inconnu (' || c.supplier_siret || ')') AS supplier_legal_name,
                    sum(c.amount_eur) AS supplier_total_eur,
                    row_number() OVER (
                        PARTITION BY b.department_code
                        ORDER BY sum(c.amount_eur) DESC
                    ) AS rn
                FROM main_staging.stg_contracts c
                JOIN main_staging.stg_buyers b ON c.buyer_siret = b.buyer_siret
                LEFT JOIN main_staging.stg_suppliers s ON c.supplier_siret = s.siret
                WHERE c.amount_eur IS NOT NULL AND b.department_code IS NOT NULL
                GROUP BY b.department_code, s.legal_name, c.supplier_siret
            )
            SELECT department_code, supplier_legal_name, supplier_total_eur
            FROM ranked WHERE rn = ?
        """
        return conn.execute(sql, [limit_per_dept]).pl()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Supplier ranking (FR-DA-02)
# ---------------------------------------------------------------------------

def supplier_ranking(
    *,
    years: list[int] | None = None,
    cpv_section: str | None = None,
    department_code: str | None = None,
    limit: int = 100,
) -> pl.DataFrame:
    """Top suppliers by total awarded value, with diversity signals."""
    conn = get_connection()
    try:
        if not table_exists(conn, "main_staging.stg_contracts"):
            return pl.DataFrame()

        where = [
            "c.amount_eur IS NOT NULL", "c.amount_eur > 0",
            "c.supplier_siret IS NOT NULL",
        ]
        params: list = []
        if years:
            placeholders = ",".join("?" for _ in years)
            where.append(f"c.notification_year IN ({placeholders})")
            params.extend(years)
        if cpv_section:
            where.append("substr(c.cpv_code, 1, 2) = ?")
            params.append(cpv_section)
        if department_code:
            where.append("b.department_code = ?")
            params.append(department_code)

        sql = f"""
            SELECT
                c.supplier_siret,
                any_value(coalesce(s.legal_name, 'Inconnu (' || c.supplier_siret || ')')) AS supplier_legal_name,
                any_value(s.naf_section)                                                   AS naf_section,
                sum(c.amount_eur)                                                          AS total_amount_eur,
                count(*)                                                                   AS contract_count,
                count(distinct c.buyer_siret)                                              AS distinct_buyer_count,
                count(distinct substr(c.cpv_code, 1, 2))                                   AS distinct_cpv_section_count,
                dense_rank() OVER (ORDER BY sum(c.amount_eur) DESC)                       AS amount_rank
            FROM main_staging.stg_contracts c
            LEFT JOIN main_staging.stg_suppliers s ON c.supplier_siret = s.siret
            LEFT JOIN main_staging.stg_buyers b     ON c.buyer_siret = b.buyer_siret
            WHERE {' AND '.join(where)}
            GROUP BY c.supplier_siret
            ORDER BY total_amount_eur DESC
            LIMIT ?
        """
        params.append(limit)
        return conn.execute(sql, params).pl()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# HHI by CPV section (FR-DA-03)
# ---------------------------------------------------------------------------

def hhi_by_sector(year: int | None = None, top_n: int = 20) -> pl.DataFrame:
    """HHI per CPV section, optionally filtered to a single year."""
    conn = get_connection()
    try:
        if not table_exists(conn, "main_staging.stg_contracts"):
            return pl.DataFrame()

        where = [
            "c.amount_eur IS NOT NULL", "c.amount_eur > 0",
            "c.supplier_siret IS NOT NULL", "c.cpv_code IS NOT NULL",
        ]
        params: list = []
        if year is not None:
            where.append("c.notification_year = ?")
            params.append(year)

        sql = f"""
            WITH supplier_sector AS (
                SELECT
                    substr(c.cpv_code, 1, 2)                                                AS cpv_section_prefix,
                    c.supplier_siret,
                    sum(c.amount_eur)                                                        AS supplier_total_eur
                FROM main_staging.stg_contracts c
                WHERE {' AND '.join(where)}
                GROUP BY 1, 2
            ),
            sector_totals AS (
                SELECT cpv_section_prefix, sum(supplier_total_eur) AS sector_total_eur
                FROM supplier_sector
                GROUP BY 1
            ),
            shares AS (
                SELECT
                    ss.cpv_section_prefix,
                    ss.supplier_siret,
                    ss.supplier_total_eur,
                    ss.supplier_total_eur / nullif(st.sector_total_eur, 0) AS share
                FROM supplier_sector ss
                JOIN sector_totals st USING (cpv_section_prefix)
            )
            SELECT
                s.cpv_section_prefix,
                coalesce(lbl.cpv_section_label, 'Section ' || s.cpv_section_prefix) AS cpv_section_label,
                st.sector_total_eur,
                sum(pow(s.share * 100, 2))                                          AS hhi,
                count(distinct s.supplier_siret)                                    AS distinct_supplier_count,
                case
                    when sum(pow(s.share * 100, 2)) < 1500 then 'competitive'
                    when sum(pow(s.share * 100, 2)) <= 2500 then 'moderate'
                    else 'concentrated'
                end                                                                 AS concentration_class
            FROM shares s
            JOIN sector_totals st USING (cpv_section_prefix)
            LEFT JOIN main_seeds.cpv_section_labels lbl ON s.cpv_section_prefix = lbl.cpv_section_prefix
            GROUP BY s.cpv_section_prefix, lbl.cpv_section_label, st.sector_total_eur
            ORDER BY st.sector_total_eur DESC
            LIMIT ?
        """
        params.append(top_n)
        return conn.execute(sql, params).pl()
    finally:
        conn.close()


def top_suppliers_in_section(
    cpv_section_prefix: str, year: int | None = None, top_n: int = 5,
) -> pl.DataFrame:
    """Top suppliers within a given CPV section (used by drill-down)."""
    conn = get_connection()
    try:
        if not table_exists(conn, "main_staging.stg_contracts"):
            return pl.DataFrame()

        where = [
            "substr(c.cpv_code, 1, 2) = ?",
            "c.amount_eur IS NOT NULL", "c.amount_eur > 0",
            "c.supplier_siret IS NOT NULL",
        ]
        params: list = [cpv_section_prefix]
        if year is not None:
            where.append("c.notification_year = ?")
            params.append(year)

        sql = f"""
            SELECT
                c.supplier_siret,
                any_value(coalesce(s.legal_name, 'Inconnu (' || c.supplier_siret || ')')) AS supplier_legal_name,
                sum(c.amount_eur)                                                          AS total_amount_eur,
                count(*)                                                                   AS contract_count
            FROM main_staging.stg_contracts c
            LEFT JOIN main_staging.stg_suppliers s ON c.supplier_siret = s.siret
            WHERE {' AND '.join(where)}
            GROUP BY c.supplier_siret
            ORDER BY total_amount_eur DESC
            LIMIT ?
        """
        params.append(top_n)
        return conn.execute(sql, params).pl()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Anomalies (FR-DA-04)
# ---------------------------------------------------------------------------

def anomalies(
    *,
    flags: list[str] | None = None,
    years: list[int] | None = None,
    min_amount_eur: float | None = None,
    department_code: str | None = None,
    limit: int = 500,
) -> pl.DataFrame:
    """Return contracts flagged with one or more anomaly rules.

    Flag evaluation mirrors `pipeline.validate.anomalies.evaluate_anomaly_flags`
    (see tests/test_anomaly_flags.py for the rule definitions). The rules are
    implemented in SQL so the filter runs entirely inside DuckDB.
    """
    conn = get_connection()
    try:
        if not table_exists(conn, "main_staging.stg_contracts"):
            return pl.DataFrame()

        where = ["c.amount_eur IS NOT NULL", "c.supplier_siret IS NOT NULL"]
        params: list = []

        if years:
            placeholders = ",".join("?" for _ in years)
            where.append(f"c.notification_year IN ({placeholders})")
            params.extend(years)
        if min_amount_eur is not None:
            where.append("c.amount_eur >= ?")
            params.append(min_amount_eur)
        if department_code:
            where.append("b.department_code = ?")
            params.append(department_code)

        sql = f"""
            WITH base AS (
                SELECT
                    c.contract_id,
                    c.notification_year,
                    c.notification_date,
                    c.buyer_siret,
                    b.buyer_name,
                    c.supplier_siret,
                    coalesce(s.legal_name, 'Inconnu (' || c.supplier_siret || ')') AS supplier_legal_name,
                    c.amount_eur,
                    c.duration_months,
                    substr(c.cpv_code, 1, 2)        AS cpv_section_prefix,
                    coalesce(lbl.cpv_section_label, 'Section ' || substr(c.cpv_code, 1, 2)) AS cpv_section_label,
                    s.creation_date                  AS supplier_creation_date,
                    s.is_active                      AS supplier_is_active,
                    coalesce(p.procedure_code, c.procedure_raw) AS procedure_code,
                    c.procedure_raw,
                    s.naf_section                    AS supplier_naf_section,
                    coalesce(naf.naf_section_label, s.naf_section) AS supplier_naf_section_label,
                    b.department_code                AS buyer_department_code,

                    (s.creation_date IS NOT NULL
                        AND c.notification_date IS NOT NULL
                        AND date_diff('day', s.creation_date, c.notification_date) BETWEEN 0 AND 90) AS is_new_supplier,
                    (cast(c.amount_eur AS BIGINT) % 10000) = 0                                       AS is_round_amount,
                    (coalesce(p.procedure_code, '') = 'MAPA' AND c.amount_eur > 90000)                AS is_single_bid,
                    (s.is_active = false)                                                              AS is_ceased_supplier,
                    (c.duration_months IS NOT NULL AND c.duration_months > 120)                       AS is_duration_outlier
                FROM main_staging.stg_contracts c
                LEFT JOIN main_staging.stg_suppliers s ON c.supplier_siret = s.siret
                LEFT JOIN main_staging.stg_buyers b     ON c.buyer_siret = b.buyer_siret
                LEFT JOIN main_seeds.procedure_taxonomy p ON c.procedure_raw = p.procedure_raw
                LEFT JOIN main_seeds.cpv_section_labels lbl ON substr(c.cpv_code, 1, 2) = lbl.cpv_section_prefix
                LEFT JOIN main_seeds.naf_section_mapping naf ON s.naf_section = naf.naf_section
                WHERE {' AND '.join(where)}
            ),
            flagged AS (
                SELECT *,
                    list_filter(
                        [case when is_new_supplier then 'new_supplier' end,
                         case when is_round_amount then 'round_amount' end,
                         case when is_single_bid then 'single_bid' end,
                         case when is_ceased_supplier then 'ceased_supplier' end,
                         case when is_duration_outlier then 'duration_outlier' end],
                        x -> x IS NOT NULL
                    ) AS anomaly_flags
                FROM base
                WHERE is_new_supplier OR is_round_amount OR is_single_bid
                   OR is_ceased_supplier OR is_duration_outlier
            )
            SELECT * FROM flagged
            ORDER BY amount_eur DESC NULLS LAST
            LIMIT ?
        """
        params.append(limit)
        df = conn.execute(sql, params).pl()

        if flags:
            wanted = set(flags)
            df = df.filter(
                pl.col("anomaly_flags").list.eval(
                    pl.element().is_in(wanted)
                ).list.any()
            )

        return df
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Pipeline health
# ---------------------------------------------------------------------------

def pipeline_run_history(limit: int = 20) -> pl.DataFrame:
    """Last N pipeline runs (status, duration, record counts)."""
    conn = get_connection()
    try:
        if not table_exists(conn, "main.pipeline_runs"):
            return pl.DataFrame()
        return conn.execute(
            """
            SELECT run_id, flow_name, started_at, finished_at,
                   records_in, records_out, error_count, status
            FROM main.pipeline_runs
            ORDER BY started_at DESC
            LIMIT ?
            """,
            [limit],
        ).pl()
    finally:
        conn.close()


def data_quality_summary() -> pl.DataFrame:
    """Aggregate count of validation failures by (field, reason)."""
    conn = get_connection()
    try:
        if not table_exists(conn, "main.data_quality_log"):
            return pl.DataFrame()
        return conn.execute(
            """
            SELECT field_name, failure_reason, count(*) AS occurrences
            FROM main.data_quality_log
            GROUP BY field_name, failure_reason
            ORDER BY occurrences DESC
            """
        ).pl()
    finally:
        conn.close()


__all__ = [
    "anomalies",
    "data_quality_summary",
    "department_totals",
    "get_connection",
    "hhi_by_sector",
    "kpi_filtered",
    "kpi_overall",
    "list_tables",
    "pipeline_run_history",
    "supplier_ranking",
    "table_exists",
    "top_supplier_by_department",
    "top_suppliers_in_section",
]