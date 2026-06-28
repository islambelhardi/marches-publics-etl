"""KPI header component (FR-DA-05).

Four metric cards at the top of every page: total contracts, total value,
unique suppliers, unique buyers. Reads either the overall KPIs or the
filtered variant depending on what the calling page passes.
"""

from __future__ import annotations

import streamlit as st

from dashboard.queries import kpi_filtered, kpi_overall


def _format_eur(value: float) -> str:
    """Format a euro amount with thousands separators and the € suffix."""
    if value >= 1e9:
        return f"€{value / 1e9:.2f} B"
    if value >= 1e6:
        return f"€{value / 1e6:.2f} M"
    if value >= 1e3:
        return f"€{value / 1e3:.1f} k"
    return f"€{value:.0f}"


def render(*, filters: dict | None = None) -> None:
    """Render the four-card KPI strip.

    Args:
        filters: Optional dict with keys `years`, `cpv_section`, `department_code`.
            When provided, KPIs reflect only the matching subset.
    """
    if filters and any(filters.values()):
        kpis = kpi_filtered(
            years=filters.get("years") or None,
            cpv_section=filters.get("cpv_section") or None,
            department_code=filters.get("department_code") or None,
        )
    else:
        kpis = kpi_overall()

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Contrats", f"{kpis['total_contracts']:,}")
    col2.metric("Valeur totale", _format_eur(kpis['total_value_eur']))
    col3.metric("Fournisseurs uniques", f"{kpis['unique_suppliers']:,}")
    col4.metric("Acheteurs uniques", f"{kpis['unique_buyers']:,}")


__all__ = ["render"]