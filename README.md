# Marchés Publics Analytics — ETL

End-to-end ETL pipeline for French public procurement data (*marchés publics*).
Ingests DECP records, enriches with SIRENE (companies) and API Geo (geography),
stores in a DuckDB warehouse via dbt, and exposes insights through a Streamlit
dashboard.

> **Status**: Phase 4 (Dashboard & polish) — local JSON extractor + SIRENE enrichment
> + dbt marts + Streamlit dashboard + data quality report.

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│  Source systems (open data)                                         │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐                          │
│  │   DECP   │  │  SIRENE  │  │ API Geo  │                          │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘                          │
│       └──────────┬──┴──────────┬──┘                                 │
│                  ▼              ▼                                    │
│  pipeline/extract + pipeline/validate                              │
│  (httpx + Luhn/CPV/amount/dates validators)                         │
│                  │                                                   │
│                  ▼                                                   │
│  DuckDB: raw.contracts · raw.sirene_responses                       │
│                  │                                                   │
│                  ▼                                                   │
│  dbt: stg_*  →  mart_contracts, mart_supplier_ranking,              │
│                mart_hhi_by_sector, mart_anomalies                   │
│                  │                                                   │
│                  ▼                                                   │
│  Streamlit: app.py + pages/{1_map,2_rankings,3_sectors,4_anomalies} │
└─────────────────────────────────────────────────────────────────────┘
```

## Quickstart

```bash
# 1. Install dependencies
make setup

# 2. (Phase 1 only) Copy the local DECP snapshot into the landing zone
mkdir -p data/raw/decp/2026-06-01
cp decp-2026-06.json data/raw/decp/2026-06-01/decp.json

# 3. Run the full load (extract -> validate -> load raw -> dbt build)
make full-load

# 4. (Optional) Run only new records since the last successful run
make incremental

# 5. Inspect the warehouse
duckdb data/warehouse.duckdb -c "SELECT count(*) FROM main_staging.stg_contracts"

# 6. Launch the dashboard
make dashboard

# 7. Regenerate the data quality report
make dq-report
```

## Streamlit dashboard

Four pages, each driven by a single KPI header (FR-DA-05):

| Page | Purpose | Reqs |
|---|---|---|
| 🗺️ Carte | Choropleth + columns per département buyer | FR-DA-01 |
| 🏆 Classement | Top suppliers with year/CPV/département filters | FR-DA-02 |
| 📊 Concentration | HHI bar chart by CPV section, drill-down | FR-DA-03 |
| ⚠️ Anomalies | Filterable table of flagged contracts | FR-DA-04 |

The landing page (`app.py`) shows overall KPIs, the last 10 pipeline runs,
and a roll-up of validation issues.

## Field reconciliation

The actual DECP JSON schema deviates from the requirements doc. See
`marches_publics_etl_requirements.md` §2.1 for the spec; in short:

| Requirements field | Actual JSON key | Notes |
|---|---|---|
| `cpv` | `codeCPV` | Often hyphenated (`"90500000-2"`) |
| `acheteur.nom` | *(missing)* | Only `acheteur.id` (SIRET); buyer names derived from SIRENE |
| `titulaires[].id` | `titulaires[].titulaire.id` | Nested under `.titulaire` |
| `procedure` (enum) | *(French text)* | `"Procédure adaptée"`, `"Appel d'offres ouvert"`, … |

## Layout

```
marches-publics-etl/
├── pipeline/        # Extractors, validators, flows, IO, observability
│   ├── extract/     # DECP / SIRENE / Geo clients
│   ├── validate/    # SIRET (Luhn) · CPV · amount · dates · anomalies
│   ├── load/        # DuckDB I/O + per-record validation pipeline
│   ├── flows/       # Prefect flows (full_load, incremental, _dbt helper)
│   ├── observability/ # pipeline_runs + data_quality_log writers
│   └── sources/     # Pluggable DataSource (local file vs DECP API)
├── dbt/             # Staging (view) + marts (table) models + seeds
│   ├── models/
│   │   ├── staging/ # stg_contracts, stg_suppliers, stg_buyers
│   │   └── marts/   # mart_contracts, mart_supplier_ranking,
│   │                #   mart_hhi_by_sector, mart_anomalies
│   └── seeds/       # NAF section map · CPV section labels · procedure taxonomy
├── dashboard/       # Streamlit app + queries + reusable components
│   ├── app.py
│   ├── pages/       # 1_map · 2_rankings · 3_sectors · 4_anomalies
│   ├── components/  # KPI header
│   └── queries/     # Central DuckDB query helpers (polars.DataFrame)
├── scripts/         # One-off scripts (fixture generator, DQ report)
├── tests/           # Unit tests + fixtures (95% coverage on pipeline/)
├── data/            # Landing, cache, warehouse (gitignored)
└── reports/         # Generated reports (dq_report.md)
```

## Make targets

| Target | Description |
|---|---|
| `make setup` | Install deps + create `.env` |
| `make full-load` | End-to-end ETL (extract → validate → load raw → dbt build) |
| `make incremental` | Re-run only records newer than last successful run |
| `make dbt-run` | Build dbt staging + mart models |
| `make dbt-test` | Run dbt tests |
| `make dq-report` | Regenerate `reports/dq_report.md` from `data_quality_log` |
| `make dashboard` | Launch Streamlit on `:8501` |
| `make test` | Run pytest with coverage |
| `make lint` / `make fmt` | Ruff |

## Deployment notes

The dashboard runs locally with `streamlit run dashboard/app.py`. To deploy
to Streamlit Community Cloud:

1. Push the repo to GitHub.
2. Create a new app on <https://share.streamlit.io> pointing at `dashboard/app.py`.
3. Add the secrets you need (none are required for the public DECP data;
   SIRENE enrichment needs `INSEE_API_TOKEN`).
4. Include the warehouse file in the deployment artefact, *or* wire a
   startup hook that runs `make full-load` against a fresh DuckDB.

## Known limitations

- SIRENE enrichment needs an `INSEE_API_TOKEN`; otherwise buyer/supplier
  names fall back to `Inconnu (SIRET)`.
- The département-level map uses a coarse centroids fallback; for a true
  choropleth, run `python -m pipeline.extract.geo` to populate
  `data/reference/communes.parquet` and wire it into `geo.communes`.
- `dbt` itself is excluded from CI because the project's Python 3.14 +
  `mashumaro` pin in `dbt-utils` is incompatible. Singular tests live in
  `dbt/tests/`.

## License

Data: Licence Ouverte / Open Licence (Etalab). Code: MIT.