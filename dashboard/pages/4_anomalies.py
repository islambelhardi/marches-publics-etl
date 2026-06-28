"""FR-DA-04 — Anomalies explorer.

Filters: flag type (multi), year, min amount, department. Flags rendered as
colored badges. Click a contract_id to copy it.
"""

from __future__ import annotations

import streamlit as st

from dashboard.components import kpi_header
from dashboard.queries import anomalies, get_connection

st.set_page_config(page_title="Anomalies", page_icon="⚠️", layout="wide")

_FLAG_LABELS = {
    "new_supplier":     ("🆕 Nouveau fournisseur",     "#3b82f6"),
    "round_amount":     ("🔢 Montant rond",            "#8b5cf6"),
    "single_bid":       ("⚖️ MAPA > 90 k€",           "#f59e0b"),
    "ceased_supplier":  ("💀 Fournisseur cessé",       "#ef4444"),
    "duration_outlier": ("⏳ Durée > 10 ans",          "#10b981"),
}


def _render_badges(flag_list: list[str]) -> str:
    """HTML badge row for a contract's flag array."""
    parts = []
    for f in flag_list or []:
        label, color = _FLAG_LABELS.get(f, (f, "#6b7280"))
        parts.append(
            f'<span style="background:{color};color:white;padding:2px 8px;'
            f'margin-right:4px;border-radius:10px;font-size:12px;">{label}</span>'
        )
    return "".join(parts) or "<em>—</em>"


def _available_years() -> list[int]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT notification_year
            FROM main_staging.stg_contracts
            WHERE notification_year IS NOT NULL
            ORDER BY 1 DESC
            """
        ).fetchall()
    finally:
        conn.close()
    return [int(r[0]) for r in rows]


def _available_departments() -> list[str]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT department_code
            FROM main_staging.stg_buyers
            WHERE department_code IS NOT NULL
            ORDER BY 1
            """
        ).fetchall()
    finally:
        conn.close()
    return [r[0] for r in rows]


def main() -> None:
    st.title("⚠️ Anomalies — contrats signalés")
    st.caption(
        "Détection automatique de contrats atypiques (FR-DA-04). "
        "Voir `pipeline/validate/anomalies.py` pour les définitions exactes."
    )

    # Filters
    all_flags = list(_FLAG_LABELS.keys())
    f1, f2, f3, f4 = st.columns([2, 1, 1, 1])
    with f1:
        selected_flags = st.multiselect(
            "Types d'anomalies",
            options=all_flags,
            default=all_flags,
            format_func=lambda f: _FLAG_LABELS.get(f, (f,))[0],
        )
    with f2:
        years = _available_years()
        year_choice = st.selectbox(
            "Année",
            options=["Toutes"] + [str(y) for y in years],
            index=0,
        )
    with f3:
        min_amount = st.number_input(
            "Montant min (€)",
            min_value=0,
            max_value=10_000_000,
            value=0,
            step=10_000,
        )
    with f4:
        departments = _available_departments()
        dept_choice = st.selectbox(
            "Département",
            options=["Tous"] + departments,
            index=0,
            disabled=not departments,
        )

    filters = {
        "years": [int(year_choice)] if year_choice != "Toutes" else None,
        "department_code": None if dept_choice == "Tous" else dept_choice,
    }
    kpi_header.render(filters=filters)

    df = anomalies(
        flags=selected_flags or None,
        years=filters["years"],
        min_amount_eur=float(min_amount) if min_amount else None,
        department_code=filters["department_code"],
        limit=500,
    )

    if df.is_empty():
        st.info("Aucun contrat ne correspond à ces filtres.")
        return

    st.divider()
    st.subheader(f"{df.height} contrats signalés")

    # We need to render badges (HTML) + a tabular view side by side.
    # Streamlit's dataframe can't render arbitrary HTML cells, so we do a
    # simple markdown table for the badges + a numeric dataframe for the rest.
    display_df = df.select([
        "contract_id",
        "notification_year",
        "amount_eur",
        "duration_months",
        "buyer_name",
        "supplier_legal_name",
        "cpv_section_label",
        "supplier_naf_section_label",
        "procedure_code",
        "anomaly_flags",
    ]).head(100)

    st.dataframe(
        display_df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "contract_id": st.column_config.TextColumn("Contrat"),
            "notification_year": st.column_config.NumberColumn("Année"),
            "amount_eur": st.column_config.NumberColumn("Montant (€)", format="%.0f"),
            "duration_months": st.column_config.NumberColumn("Durée (mois)"),
            "buyer_name": st.column_config.TextColumn("Acheteur"),
            "supplier_legal_name": st.column_config.TextColumn("Fournisseur"),
            "cpv_section_label": st.column_config.TextColumn("Section CPV"),
            "supplier_naf_section_label": st.column_config.TextColumn("NAF"),
            "procedure_code": st.column_config.TextColumn("Procédure"),
            "anomaly_flags": st.column_config.ListColumn("Anomalies"),
        },
    )

    # Badge roll-up — show how many contracts carry each flag.
    import polars as pl
    counts = (
        df.explode("anomaly_flags")
          .group_by("anomaly_flags")
          .agg(pl.len().alias("count"))
          .sort("count", descending=True)
    )
    if not counts.is_empty():
        st.divider()
        st.subheader("Répartition par type")
        cols = st.columns(len(counts))
        for col, row in zip(cols, counts.iter_rows(named=True)):
            label, color = _FLAG_LABELS.get(row["anomaly_flags"], (row["anomaly_flags"], "#6b7280"))
            col.markdown(
                f'<div style="background:{color};color:white;padding:12px;border-radius:8px;text-align:center;">'
                f'<div style="font-size:24px;font-weight:bold;">{row["count"]}</div>'
                f'<div style="font-size:12px;">{label}</div></div>',
                unsafe_allow_html=True,
            )

    st.download_button(
        "📥 Télécharger (CSV)",
        data=df.to_pandas().to_csv(index=False).encode("utf-8"),
        file_name="anomalies.csv",
        mime="text/csv",
    )


if __name__ == "__main__":
    main()