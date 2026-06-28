"""Integration tests for the DuckDB IO layer."""

from __future__ import annotations

import uuid
from pathlib import Path

from pipeline.extract.decp import RawContract
from pipeline.load.duckdb_io import (
    bulk_insert,
    create_raw_schema,
    get_connection,
    validate_record,
)
from tests.conftest import make_valid_siret


def _make_raw(
    contract_id: str = "TEST-001",
    *,
    montant: float = 1000.0,
    date_notification: str = "2024-01-15",
    date_publication: str = "2024-01-20",
    code_cpv: str = "45000000",
    acheteur_id: str | None = None,
    titulaire_siret: str | None = None,
    source: str = "test",
    procedure: str = "Appel d'offres ouvert",
) -> RawContract:
    return RawContract(
        contract_id=contract_id,
        objet="Test contract",
        montant=montant,
        date_notification=__parse(date_notification),
        date_publication=__parse(date_publication),
        acheteur_id=acheteur_id if acheteur_id is not None else make_valid_siret("2543007590002"),
        titulaires=[
            titulaire_siret if titulaire_siret is not None else make_valid_siret("7328293200007")
        ],
        code_cpv=code_cpv,
        duree_mois=12,
        procedure_raw=procedure,
        forme_prix="Unitaire",
        lieu_code="75",
        lieu_type_code="Code département",
        nature="Marché",
        source=source,
    )


def __parse(s: str):
    from datetime import date as _date

    if s is None:
        return None
    y, m, d = s.split("-")
    return _date(int(y), int(m), int(d))


class TestValidateRecord:
    def test_normal_record(self) -> None:
        rec = _make_raw()
        row = validate_record(rec, run_id="run-1")
        assert row["contract_id"] == "TEST-001"
        assert row["montant"] == 1000.0
        assert row["montant_normalized"] == 1000.0
        assert row["montant_reason"] is None
        assert row["cpv_code"] == "45000000"
        expected_siret = make_valid_siret("7328293200007")
        assert row["primary_supplier_siret"] == expected_siret
        assert row["primary_supplier_valid"] is True
        assert row["run_id"] == "run-1"

    def test_hyphenated_cpv_normalized(self) -> None:
        rec = _make_raw(code_cpv="90500000-2")
        row = validate_record(rec, run_id="run-1")
        assert row["cpv_code"] == "90500000"
        assert row["cpv_reason"] == "cpv_normalized"

    def test_amount_in_cents_detected(self) -> None:
        rec = _make_raw(montant=75_000_000)
        row = validate_record(rec, run_id="run-1")
        assert row["montant_normalized"] == 750_000.0
        assert row["montant_reason"] == "cents_converted"

    def test_invalid_siret_flagged(self) -> None:
        rec = _make_raw(titulaire_siret="FR079")
        row = validate_record(rec, run_id="run-1")
        assert row["primary_supplier_valid"] is False
        assert row["primary_supplier_reason"] in ("non_numeric", "wrong_length")

    def test_missing_notification_falls_back(self) -> None:
        rec = _make_raw(date_notification="2024-01-15")
        rec = RawContract(
            **{**rec.__dict__, "date_notification": None}  # type: ignore[arg-type]
        )
        row = validate_record(rec, run_id="run-1")
        assert row["date_substituted"] is True
        assert row["date_notification"] is not None


class TestDuckDBIO:
    def test_create_schema(self, tmp_duckdb: Path) -> None:
        conn = get_connection(tmp_duckdb)
        try:
            create_raw_schema(conn)
            tables = conn.execute(
                "SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_schema = 'raw'"
            ).fetchall()
            assert ("raw", "contracts") in tables
        finally:
            conn.close()

    def test_insert_and_query(self, tmp_duckdb: Path) -> None:
        conn = get_connection(tmp_duckdb)
        try:
            create_raw_schema(conn)
            rec = _make_raw()
            run_id = str(uuid.uuid4())
            row = validate_record(rec, run_id=run_id)
            count = bulk_insert(conn, [row], run_id=run_id)
            assert count == 1

            result = conn.execute(
                "SELECT contract_id, cpv_code, montant_normalized, primary_supplier_valid "
                "FROM raw.contracts"
            ).fetchall()
            assert len(result) == 1
            assert result[0][0] == "TEST-001"
            assert result[0][1] == "45000000"
            assert result[0][2] == 1000.0
            assert result[0][3] is True
        finally:
            conn.close()

    def test_upsert_replaces_on_duplicate(self, tmp_duckdb: Path) -> None:
        conn = get_connection(tmp_duckdb)
        try:
            create_raw_schema(conn)
            run_id = str(uuid.uuid4())
            row = validate_record(_make_raw(montant=1000.0), run_id=run_id)
            bulk_insert(conn, [row], run_id=run_id)
            row2 = validate_record(_make_raw(montant=2000.0), run_id=run_id)
            bulk_insert(conn, [row2], run_id=run_id)
            count = conn.execute("SELECT count(*) FROM raw.contracts").fetchone()[0]
            assert count == 1
            amount = conn.execute(
                "SELECT montant_normalized FROM raw.contracts WHERE contract_id = 'TEST-001'"
            ).fetchone()[0]
            assert amount == 2000.0
        finally:
            conn.close()

    def test_batch_insert(self, tmp_duckdb: Path) -> None:
        conn = get_connection(tmp_duckdb)
        try:
            create_raw_schema(conn)
            run_id = str(uuid.uuid4())
            rows = [
                validate_record(_make_raw(contract_id=f"TEST-{i:03d}"), run_id=run_id)
                for i in range(250)
            ]
            count = bulk_insert(conn, rows, run_id=run_id, batch_size=100)
            assert count == 250
            assert conn.execute("SELECT count(*) FROM raw.contracts").fetchone()[0] == 250
        finally:
            conn.close()
