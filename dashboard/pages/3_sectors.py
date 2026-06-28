"""FR-DA-03 — HHI by CPV section, colour-coded by concentration class.

Click a bar to drill down into the top suppliers within that section.
"""

from __future__ import annotations

import polars as pl
import streamlit as st

from dashboard.components import kpi_header
from dashboard.queries import hhi_by_sector, top_suppliers_in_section

st.set_page_config(page_title="Concentration sectorielle", page_icon="📊", layout="wide")

_CONCENTRATION_COLOR = {
    "competitive": "#10b981",    # green
    "moderate":    "#f59e0b",    # amber
    "concentrated": "#ef4444",   # red
}


def main() -> None:
    st.title("📊 Concentration sectorielle (HHI)")
    st.caption(
        "Indice de Herfindahl-Hirschman par section CPV (FR-DA-03). "
        "< 1500 = compétitif · 1500–2500 = modéré · > 2500 = concentré."
    )

    col_f1, col_f2 = st.columns([1, 2])
    with col_f1:
        year = st.number_input(
            "Année",
            min_value=2020, max_value=2030,
            value=2025, step=1,
        )
    with col_f2:
        top_n = st.slider("Top N sections", min_value=5, max_value=50, value=15, step=5)

    kpi_header.render(filters={"years": [int(year)]})

    df = hhi_by_sector(year=int(year), top_n=int(top_n))
    if df.is_empty():
        st.info("Aucun secteur pour ce filtre.")
        return

    df = df.with_columns(
        pl.col("concentration_class").replace_strict(_CONCENTRATION_COLOR, default="#9ca3af").alias("color"),
    )

    st.divider()
    st.subheader(f"Top {len(df)} sections CPV — {int(year)}")

    # Streamlit's built-in bar_chart can't use a per-bar color, so we use Altair
    # for the colour-coded version.
    try:
        import altair as alt
        chart = (
            alt.Chart(df.to_pandas())
            .mark_bar()
            .encode(
                x=alt.X("cpv_section_label:N", sort="-y", axis=alt.Axis(labelAngle=-30, title="Section CPV")),
                y=alt.Y("hhi:Q", title="HHI"),
                color=alt.Color("color:N", scale=None, legend=None),
                tooltip=[
                    alt.Tooltip("cpv_section_prefix:N", title="Code"),
                    alt.Tooltip("cpv_section_label:N", title="Section"),
                    alt.Tooltip("hhi:Q", title="HHI", format=".1f"),
                    alt.Tooltip("concentration_class:N", title="Classe"),
                    alt.Tooltip("sector_total_eur:Q", title="Valeur totale (€)", format=",.0f"),
                    alt.Tooltip("distinct_supplier_count:Q", title="# Fournisseurs"),
                ],
            )
            .properties(height=420)
            .interactive()
        )
        st.altair_chart(chart, use_container_width=True)
    except ImportError:
        st.bar_chart(df.to_pandas(), x="cpv_section_label", y="hhi")

    # Concentration legend
    legend_cols = st.columns(3)
    for col, (label, color) in zip(legend_cols, _CONCENTRATION_COLOR.items()):
        col.markdown(
            f'<span style="display:inline-block;width:12px;height:12px;background:{color};'
            f'margin-right:6px;border-radius:2px;"></span> {label}',
            unsafe_allow_html=True,
        )

    st.divider()

    # Drill-down
    st.subheader("Drill-down — Top 5 fournisseurs dans une section")
    section_options = {
        f"{row['cpv_section_prefix']} — {row['cpv_section_label']}": row['cpv_section_prefix']
        for row in df.iter_rows(named=True)
    }
    chosen = st.selectbox("Choisir une section", options=list(section_options.keys()))
    if chosen:
        prefix = section_options[chosen]
        top = top_suppliers_in_section(prefix, year=int(year), top_n=5)
        if top.is_empty():
            st.info("Pas de fournisseurs détaillés pour cette section.")
        else:
            st.dataframe(
                top,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "supplier_legal_name": st.column_config.TextColumn("Fournisseur"),
                    "supplier_siret": st.column_config.TextColumn("SIRET"),
                    "total_amount_eur": st.column_config.NumberColumn("Valeur (€)", format="%.0f"),
                    "contract_count": st.column_config.NumberColumn("Contrats"),
                },
            )


if __name__ == "__main__":
    main()