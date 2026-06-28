"""Re-export the central DuckDB query helpers.

The actual helpers live in `dashboard/queries/queries.py` (matching the
layout requested in `marches_publics_etl_requirements.md` §4.2). Importing
from the package resolves here so callers can use either:
    from dashboard.queries import kpi_overall
    from dashboard.queries.queries import kpi_overall
"""

from dashboard.queries.queries import (  # noqa: F401
    anomalies,
    data_quality_summary,
    department_totals,
    get_connection,
    hhi_by_sector,
    kpi_filtered,
    kpi_overall,
    list_tables,
    pipeline_run_history,
    supplier_ranking,
    table_exists,
    top_supplier_by_department,
    top_suppliers_in_section,
)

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