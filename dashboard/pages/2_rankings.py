"""FR-DA-02 — Supplier ranking table with year / CPV section / department filters."""

from __future__ import annotations

import streamlit as st

from dashboard.components import kpi_header
from dashboard.queries import get_connection, supplier_ranking

st.set_page_config(page_title="Classement fournisseurs", page_icon="🏆", layout="wide")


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


def _available_cpv_sections() -> list[str]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT substr(cpv_code, 1, 2) AS prefix
            FROM main_staging.stg_contracts
            WHERE cpv_code IS NOT NULL
            ORDER BY 1
            """
        ).fetchall()
    finally:
        conn.close()
    return [r[0] for r in rows if r[0]]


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
    st.title("🏆 Classement des fournisseurs")
    st.caption("Top SIRET par valeur attribuée, avec signaux de diversité (FR-DA-02).")

    # Filter sidebar
    years = _available_years()
    cpv_sections = _available_cpv_sections()
    departments = _available_departments()

    f1, f2, f3, f4 = st.columns([1, 1, 1, 1])
    with f1:
        year_choice = st.selectbox(
            "Année",
            options=["Toutes"] + [str(y) for y in years],
            index=0,
        )
    with f2:
        cpv_choice = st.selectbox(
            "Section CPV",
            options=["Toutes"] + cpv_sections,
            index=0,
        )
    with f3:
        dept_choice = st.selectbox(
            "Département acheteur",
            options=["Tous"] + departments,
            index=0,
            disabled=not departments,
        )
    with f4:
        limit = st.number_input("Limite", min_value=10, max_value=1000, value=100, step=50)

    filters = {
        "years": [int(year_choice)] if year_choice != "Toutes" else None,
        "cpv_section": None if cpv_choice == "Toutes" else cpv_choice,
        "department_code": None if dept_choice == "Tous" else dept_choice,
    }
    kpi_header.render(filters=filters)

    df = supplier_ranking(
        years=filters["years"],
        cpv_section=filters["cpv_section"],
        department_code=filters["department_code"],
        limit=int(limit),
    )

    if df.is_empty():
        st.info("Aucun fournisseur ne correspond à ces filtres.")
        return

    st.divider()

    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "amount_rank": st.column_config.NumberColumn("Rang", format="%d"),
            "supplier_siret": st.column_config.TextColumn("SIRET"),
            "supplier_legal_name": st.column_config.TextColumn("Fournisseur"),
            "naf_section": st.column_config.TextColumn("NAF"),
            "total_amount_eur": st.column_config.NumberColumn("Valeur totale (€)", format="%.0f"),
            "contract_count": st.column_config.NumberColumn("Contrats"),
            "distinct_buyer_count": st.column_config.NumberColumn("Acheteurs distincts"),
            "distinct_cpv_section_count": st.column_config.NumberColumn("Sections CPV distinctes"),
        },
    )

    st.download_button(
        "📥 Télécharger (CSV)",
        data=df.to_pandas().to_csv(index=False).encode("utf-8"),
        file_name="supplier_ranking.csv",
        mime="text/csv",
    )


if __name__ == "__main__":
    main()