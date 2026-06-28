"""Marchés Publics Analytics — Streamlit dashboard entry point.

Launch:    streamlit run dashboard/app.py

The page files in `dashboard/pages/` are auto-discovered by Streamlit. This
top-level file hosts the landing page and shows a quick project status block
so a first-time visitor knows whether the warehouse is populated and fresh.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import streamlit as st

from dashboard.components import kpi_header
from dashboard.queries import (
    data_quality_summary,
    pipeline_run_history,
    table_exists,
)
from pipeline.config import get_settings

st.set_page_config(
    page_title="Marchés Publics Analytics",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _warehouse_ready() -> bool:
    """True when the staging layer has been built."""
    settings = get_settings()
    if not settings.duckdb_path.exists():
        return False
    try:
        conn_args = {"database": str(settings.duckdb_path), "read_only": True}
        import duckdb  # local import to avoid a hard dep at module import
        with duckdb.connect(**conn_args) as conn:
            return table_exists(conn, "main_staging.stg_contracts")
    except Exception:
        return False


def _data_freshness() -> str:
    """Human-readable freshness string from the most recent successful run."""
    runs = pipeline_run_history(limit=1)
    if runs.is_empty():
        return "Aucune exécution enregistrée"
    finished = runs["finished_at"][0]
    if finished is None:
        return "Exécution en cours"
    return f"Dernière ingestion : {finished}"


def main() -> None:
    settings = get_settings()

    st.title("🏛️ Marchés Publics Analytics")
    st.caption(
        "Pipeline ETL pour les données françaises de commande publique "
        "(DECP + SIRENE + API Geo → DuckDB → dbt → Streamlit)."
    )

    if not _warehouse_ready():
        st.error(
            "**Entrepôt introuvable.** Lance le pipeline avant d'ouvrir le dashboard :\n\n"
            "```bash\nmake setup\nmake full-load\n```\n\n"
            f"Chemin attendu : `{settings.duckdb_path}`"
        )
        st.stop()

    # KPI header (FR-DA-05)
    kpi_header.render()

    st.divider()

    st.subheader("État du pipeline")
    c1, c2 = st.columns([2, 1])
    with c1:
        st.write(_data_freshness())
        runs = pipeline_run_history(limit=10)
        if not runs.is_empty():
            st.dataframe(
                runs,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "started_at": st.column_config.DatetimeColumn("Démarré", format="DD/MM/YYYY HH:mm"),
                    "finished_at": st.column_config.DatetimeColumn("Terminé", format="DD/MM/YYYY HH:mm"),
                    "records_in": st.column_config.NumberColumn("Entrées"),
                    "records_out": st.column_config.NumberColumn("Sorties"),
                    "error_count": st.column_config.NumberColumn("Erreurs"),
                    "status": st.column_config.TextColumn("Statut"),
                    "run_id": None,
                    "flow_name": st.column_config.TextColumn("Flow"),
                },
            )
    with c2:
        st.write("**Validation des données**")
        dq = data_quality_summary()
        if dq.is_empty():
            st.info("Pas encore d'incidents qualité enregistrés.")
        else:
            st.dataframe(dq, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Navigation")
    st.markdown(
        """
        - 🗺️ **Carte** — *Choroplèthe par département* (FR-DA-01)
        - 🏆 **Classement fournisseurs** — *Top SIRET par valeur attribuée* (FR-DA-02)
        - 📊 **Concentration sectorielle** — *Indice HHI par section CPV* (FR-DA-03)
        - ⚠️ **Anomalies** — *Contrats signalés* (FR-DA-04)

        Chaque page applique automatiquement les filtres sélectionnés à ses
        indicateurs clés (FR-DA-05).
        """
    )

    st.caption(
        f"Warehouse : `{settings.duckdb_path}`  •  Démarré : {datetime.utcnow():%Y-%m-%d %H:%M UTC}"
    )


if __name__ == "__main__":
    main()