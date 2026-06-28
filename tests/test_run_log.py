"""Unit tests for `pipeline.observability.run_log`."""

from __future__ import annotations

import duckdb

from pipeline.observability import (
    create_observability_schema,
    finish_run,
    log_quality_issues,
    start_run,
)


def _make_conn() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    create_observability_schema(conn)
    return conn


def _make_row(
    contract_id: str = "C-001",
    *,
    primary_supplier_siret: str | None = "12345678901234",
    primary_supplier_reason: str | None = None,
    cpv_code: str | None = "45000000",
    cpv_reason: str | None = None,
    montant_normalized: float | None = 100.0,
    montant_reason: str | None = None,
    date_notification=None,
    date_reason: str | None = None,
) -> dict:
    return {
        "contract_id": contract_id,
        "primary_supplier_siret": primary_supplier_siret,
        "primary_supplier_valid": primary_supplier_reason is None,
        "primary_supplier_reason": primary_supplier_reason,
        "cpv_code": cpv_code,
        "cpv_reason": cpv_reason,
        "montant_normalized": montant_normalized,
        "montant_reason": montant_reason,
        "date_notification": date_notification,
        "date_reason": date_reason,
    }


class TestCreateSchema:
    def test_creates_tables(self) -> None:
        conn = _make_conn()
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
            ).fetchall()
        }
        assert "pipeline_runs" in tables
        assert "data_quality_log" in tables


class TestStartRun:
    def test_inserts_running_row(self) -> None:
        conn = _make_conn()
        start_run(conn, run_id="r1", flow_name="test")
        row = conn.execute(
            "SELECT run_id, flow_name, status FROM pipeline_runs WHERE run_id = 'r1'"
        ).fetchone()
        assert row == ("r1", "test", "running")

    def test_upsert_overwrites_status(self) -> None:
        conn = _make_conn()
        start_run(conn, run_id="r1", flow_name="test")
        start_run(conn, run_id="r1", flow_name="test")
        # Should not error; status stays "running"


class TestFinishRun:
    def test_updates_stats(self) -> None:
        conn = _make_conn()
        start_run(conn, run_id="r1", flow_name="test")
        finish_run(
            conn,
            run_id="r1",
            records_in=100,
            records_out=98,
            error_count=2,
            status="success",
        )
        row = conn.execute(
            "SELECT records_in, records_out, error_count, status FROM pipeline_runs WHERE run_id = 'r1'"
        ).fetchone()
        assert row == (100, 98, 2, "success")


class TestLogQualityIssues:
    def test_no_issues_no_rows(self) -> None:
        conn = _make_conn()
        rows = [_make_row()]
        n = log_quality_issues(conn, rows, run_id="r1")
        assert n == 0
        count = conn.execute("SELECT count(*) FROM data_quality_log").fetchone()[0]
        assert count == 0

    def test_logs_siret_issue(self) -> None:
        conn = _make_conn()
        rows = [_make_row(primary_supplier_siret="bad", primary_supplier_reason="luhn_failed")]
        n = log_quality_issues(conn, rows, run_id="r1")
        assert n == 1
        row = conn.execute(
            "SELECT run_id, contract_id, field_name, original_value, failure_reason "
            "FROM data_quality_log"
        ).fetchone()
        assert row == ("r1", "C-001", "primary_supplier_siret", "bad", "luhn_failed")

    def test_logs_cpv_issue(self) -> None:
        conn = _make_conn()
        rows = [_make_row(cpv_code="45000000", cpv_reason="cpv_normalized")]
        n = log_quality_issues(conn, rows, run_id="r1")
        assert n == 1
        row = conn.execute(
            "SELECT field_name, original_value, failure_reason FROM data_quality_log"
        ).fetchone()
        assert row == ("cpv_code", "45000000", "cpv_normalized")

    def test_logs_amount_issue(self) -> None:
        conn = _make_conn()
        rows = [_make_row(montant_normalized=750.0, montant_reason="cents_converted")]
        n = log_quality_issues(conn, rows, run_id="r1")
        assert n == 1
        row = conn.execute(
            "SELECT field_name, original_value, failure_reason FROM data_quality_log"
        ).fetchone()
        assert row == ("montant_normalized", "750.0", "cents_converted")

    def test_logs_date_issue(self) -> None:
        conn = _make_conn()
        rows = [_make_row(date_notification=None, date_reason="unparseable")]
        n = log_quality_issues(conn, rows, run_id="r1")
        assert n == 1
        row = conn.execute(
            "SELECT field_name, original_value, failure_reason FROM data_quality_log"
        ).fetchone()
        assert row == ("date_notification", "None", "unparseable")

    def test_logs_multiple_issues_per_row(self) -> None:
        conn = _make_conn()
        rows = [
            _make_row(
                primary_supplier_reason="luhn_failed",
                cpv_reason="cpv_normalized",
                montant_reason="cents_converted",
            )
        ]
        n = log_quality_issues(conn, rows, run_id="r1")
        assert n == 3

    def test_uses_run_id(self) -> None:
        conn = _make_conn()
        rows = [_make_row(primary_supplier_reason="luhn_failed")]
        log_quality_issues(conn, rows, run_id="run-XYZ")
        row = conn.execute("SELECT run_id FROM data_quality_log").fetchone()
        assert row[0] == "run-XYZ"

    def test_serializes_list_values(self) -> None:
        conn = _make_conn()
        rows = [_make_row(primary_supplier_siret=["a", "b"], primary_supplier_reason="luhn_failed")]
        n = log_quality_issues(conn, rows, run_id="r1")
        assert n == 1
        row = conn.execute("SELECT original_value FROM data_quality_log").fetchone()
        # Serialized to JSON
        assert '"a"' in row[0] and '"b"' in row[0]

    def test_id_starts_at_1(self) -> None:
        conn = _make_conn()
        rows = [_make_row(primary_supplier_reason="luhn_failed")]
        log_quality_issues(conn, rows, run_id="r1")
        row = conn.execute("SELECT id FROM data_quality_log").fetchone()
        assert row[0] == 1

    def test_id_increments_across_calls(self) -> None:
        conn = _make_conn()
        log_quality_issues(
            conn,
            [_make_row(primary_supplier_reason="luhn_failed")],
            run_id="r1",
        )
        log_quality_issues(
            conn,
            [_make_row(primary_supplier_reason="luhn_failed")],
            run_id="r1",
        )
        ids = [r[0] for r in conn.execute("SELECT id FROM data_quality_log ORDER BY id").fetchall()]
        assert ids == [1, 2]
