"""DuckDB connection helpers + schema management.

Phase 1 keeps things simple: one `raw.contracts` table with all the normalized
fields from the validator stage. Future phases add `stg_*` and `mart_*` schemas
via dbt (which uses the same DuckDB file).
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import duckdb

from pipeline.extract.decp import RawContract
from pipeline.validate.amount import normalize_amount
from pipeline.validate.cpv import normalize_cpv
from pipeline.validate.dates import coalesce_date
from pipeline.validate.siret import check_siret


def get_connection(path: Path | str) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection, creating parent dirs as needed."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(p))


def create_raw_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create the `raw` schema and `raw.contracts` table if missing."""
    conn.execute("CREATE SCHEMA IF NOT EXISTS raw")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS raw.contracts (
            contract_id        VARCHAR PRIMARY KEY,
            objet              VARCHAR,
            montant            DOUBLE,
            montant_normalized DOUBLE,
            montant_reason     VARCHAR,
            date_notification  DATE,
            date_publication   DATE,
            date_substituted   BOOLEAN,
            date_reason        VARCHAR,
            acheteur_id        VARCHAR,
            titulaires         VARCHAR[],
            cpv_raw            VARCHAR,
            cpv_code           VARCHAR,
            cpv_reason         VARCHAR,
            duree_mois         INTEGER,
            procedure_raw      VARCHAR,
            forme_prix         VARCHAR,
            lieu_code          VARCHAR,
            lieu_type_code     VARCHAR,
            nature             VARCHAR,
            source             VARCHAR,
            id_accord_cadre    VARCHAR,
            primary_supplier_siret   VARCHAR,
            primary_supplier_valid   BOOLEAN,
            primary_supplier_reason  VARCHAR,
            raw                JSON,
            ingested_at        TIMESTAMP DEFAULT current_timestamp,
            run_id             VARCHAR
        )
        """
    )

    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_raw_contracts_date_notif "
        "ON raw.contracts(date_notification)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_raw_contracts_source ON raw.contracts(source)")


def bulk_insert(
    conn: duckdb.DuckDBPyConnection,
    rows: Iterable[dict],
    *,
    run_id: str,
    batch_size: int = 2_000,
) -> int:
    """Insert a batch of validated rows using `INSERT OR REPLACE`.

    Returns the number of rows written.
    """
    count = 0
    pending: list[dict] = []

    def _flush(batch: list[dict]) -> None:
        if not batch:
            return
        # DuckDB's executemany handles list-of-tuples cleanly.
        conn.executemany(
            """
            INSERT OR REPLACE INTO raw.contracts (
                contract_id, objet, montant, montant_normalized, montant_reason,
                date_notification, date_publication, date_substituted, date_reason,
                acheteur_id, titulaires,
                cpv_raw, cpv_code, cpv_reason,
                duree_mois, procedure_raw, forme_prix,
                lieu_code, lieu_type_code,
                nature, source, id_accord_cadre,
                primary_supplier_siret, primary_supplier_valid, primary_supplier_reason,
                raw, run_id
            ) VALUES (
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?
            )
            """,
            [_to_row_tuple(r) for r in batch],
        )

    for row in rows:
        pending.append(row)
        if len(pending) >= batch_size:
            _flush(pending)
            count += len(pending)
            pending = []
    if pending:
        _flush(pending)
        count += len(pending)
    return count


def _to_row_tuple(row: dict) -> tuple:
    """Order matters: matches the INSERT column list above."""
    import json

    return (
        row["contract_id"],
        row.get("objet"),
        row.get("montant"),
        row.get("montant_normalized"),
        row.get("montant_reason"),
        row.get("date_notification"),
        row.get("date_publication"),
        row.get("date_substituted"),
        row.get("date_reason"),
        row.get("acheteur_id"),
        row.get("titulaires") or [],
        row.get("cpv_raw"),
        row.get("cpv_code"),
        row.get("cpv_reason"),
        row.get("duree_mois"),
        row.get("procedure_raw"),
        row.get("forme_prix"),
        row.get("lieu_code"),
        row.get("lieu_type_code"),
        row.get("nature"),
        row.get("source"),
        row.get("id_accord_cadre"),
        row.get("primary_supplier_siret"),
        row.get("primary_supplier_valid"),
        row.get("primary_supplier_reason"),
        json.dumps(row.get("raw") or {}),
        row.get("run_id"),
    )


def validate_record(rec: RawContract, *, run_id: str) -> dict:
    """Run all per-record validators and produce a row dict ready for insert."""
    cpv = normalize_cpv(rec.code_cpv)
    amount = normalize_amount(rec.montant)
    date_check = coalesce_date(
        notification=rec.date_notification.isoformat() if rec.date_notification else None,
        publication=rec.date_publication.isoformat() if rec.date_publication else None,
    )

    primary = rec.primary_supplier_id()
    siret_check = check_siret(primary)

    return {
        "contract_id": rec.contract_id,
        "objet": rec.objet,
        "montant": rec.montant,
        "montant_normalized": amount.amount,
        "montant_reason": amount.reason,
        "date_notification": date_check.value,
        "date_publication": rec.date_publication,
        "date_substituted": date_check.substituted,
        "date_reason": date_check.reason,
        "acheteur_id": rec.acheteur_id,
        "titulaires": rec.titulaires,
        "cpv_raw": rec.code_cpv,
        "cpv_code": cpv.code,
        "cpv_reason": cpv.reason,
        "duree_mois": rec.duree_mois,
        "procedure_raw": rec.procedure_raw,
        "forme_prix": rec.forme_prix,
        "lieu_code": rec.lieu_code,
        "lieu_type_code": rec.lieu_type_code,
        "nature": rec.nature,
        "source": rec.source,
        "id_accord_cadre": rec.id_accord_cadre,
        "primary_supplier_siret": siret_check.cleaned,
        "primary_supplier_valid": siret_check.is_valid,
        "primary_supplier_reason": siret_check.reason,
        "raw": rec.raw,
        "run_id": run_id,
    }


def create_sirene_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create the `raw.sirene_responses` table if missing."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS raw.sirene_responses (
            siret            VARCHAR PRIMARY KEY,
            status           VARCHAR NOT NULL,
            legal_name       VARCHAR,
            naf_code         VARCHAR,
            legal_form_code  VARCHAR,
            employee_bracket VARCHAR,
            creation_date    DATE,
            is_active        BOOLEAN,
            department_code  VARCHAR,
            region_code      VARCHAR,
            payload          JSON,
            fetched_at       TIMESTAMP,
            ttl_until        TIMESTAMP
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_raw_sirene_status ON raw.sirene_responses(status)")


def ingest_sirene_cache(
    conn: duckdb.DuckDBPyConnection,
    cache_db_path: Path | str,
) -> int:
    """Replace `raw.sirene_responses` with the current contents of the SQLite cache.

    The SIRENE SQLite cache stores the raw JSON payload in a single `lookups`
    table. We project the JSON into the columns the dbt staging models need.
    Returns the number of rows written.
    """
    import json
    import sqlite3

    cache_path = Path(cache_db_path)
    if not cache_path.exists():
        conn.execute("DELETE FROM raw.sirene_responses")
        return 0

    sirene_conn = sqlite3.connect(str(cache_path))
    sirene_conn.row_factory = sqlite3.Row
    try:
        rows = sirene_conn.execute(
            "SELECT siret, status, payload, fetched_at, ttl_until FROM lookups"
        ).fetchall()
    finally:
        sirene_conn.close()

    projected: list[tuple] = []
    for row in rows:
        siret, status, payload_text, fetched_at, ttl_until = (
            row["siret"],
            row["status"],
            row["payload"],
            row["fetched_at"],
            row["ttl_until"],
        )
        if not payload_text or status != "ok":
            projected.append(
                (
                    siret,
                    status,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    fetched_at,
                    ttl_until,
                )
            )
            continue

        try:
            payload = json.loads(payload_text)
        except (TypeError, ValueError):
            projected.append(
                (
                    siret,
                    status,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    payload_text,
                    fetched_at,
                    ttl_until,
                )
            )
            continue

        etab = payload.get("etablissement") or {}
        ul = etab.get("uniteLegale") or {}
        adr = etab.get("adresseEtablissement") or {}
        legal_name = ul.get("denominationUniteLegale")
        if not legal_name:
            # Some entries use periode.* fields; we accept the canonical field.
            legal_name = ul.get("nomUniteLegale") or ul.get("prenomUsuelUniteLegale")
        naf_code = ul.get("activitePrincipaleUniteLegale")
        legal_form_code = str(ul.get("categorieJuridiqueUniteLegale") or "") or None
        employee_bracket = ul.get("trancheEffectifsUniteLegale")
        creation_date_str = ul.get("dateCreationUniteLegale")
        is_active = ul.get("etatAdministratifUniteLegale") == "A"
        department_code = (adr.get("codePostalEtablissement") or "")[:2] or None
        region_code = ul.get("region")

        projected.append(
            (
                siret,
                status,
                legal_name,
                naf_code,
                legal_form_code,
                employee_bracket,
                creation_date_str,
                is_active,
                department_code,
                region_code,
                payload_text,
                fetched_at,
                ttl_until,
            )
        )

    conn.execute("DELETE FROM raw.sirene_responses")
    if projected:
        conn.executemany(
            """
            INSERT INTO raw.sirene_responses (
                siret, status, legal_name, naf_code, legal_form_code,
                employee_bracket, creation_date, is_active,
                department_code, region_code, payload, fetched_at, ttl_until
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            projected,
        )
    return len(projected)


__all__ = [
    "get_connection",
    "create_raw_schema",
    "create_sirene_schema",
    "bulk_insert",
    "validate_record",
    "ingest_sirene_cache",
]
