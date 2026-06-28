"""Unit tests for `pipeline.validate.anomalies`.

The dbt SQL model `mart_anomalies` re-implements these rules in SQL. We test
the Python version here because it's fast, has no dbt dependency, and is the
single source of truth for the flag thresholds.
"""

from __future__ import annotations

from datetime import date

from pipeline.validate.anomalies import (
    DURATION_OUTLIER_MONTHS,
    NEW_SUPPLIER_WINDOW_DAYS,
    ROUND_AMOUNT_STEP,
    SINGLE_BID_MIN_EUR,
    SINGLE_BID_PROCEDURE_CODE,
    AnomalyFlags,
    evaluate_anomaly_flags,
)


class TestNewSupplier:
    def test_created_30_days_before_notification(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=date(2024, 1, 1),
            supplier_is_active=True,
            notification_date=date(2024, 1, 31),
        )
        assert flags.new_supplier is True

    def test_created_on_same_day_as_notification(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=date(2024, 1, 15),
            supplier_is_active=True,
            notification_date=date(2024, 1, 15),
        )
        assert flags.new_supplier is True

    def test_created_at_exact_90_days_boundary(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=date(2024, 1, 1),
            supplier_is_active=True,
            notification_date=date(2024, 4, 1),  # 2024 is a leap year: 91 days from Jan 1
        )
        # 2024-04-01 minus 2024-01-01 = 91 days, just outside the window
        assert flags.new_supplier is False

        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=date(2024, 1, 1),
            supplier_is_active=True,
            notification_date=date(2024, 3, 31),  # exactly 90 days
        )
        assert flags.new_supplier is True

    def test_created_91_days_before_is_not_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=date(2024, 1, 1),
            supplier_is_active=True,
            notification_date=date(2024, 4, 1),  # 2024 is a leap year: 91 days
        )
        assert flags.new_supplier is False

    def test_created_after_notification_is_not_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=date(2024, 6, 1),
            supplier_is_active=True,
            notification_date=date(2024, 1, 1),
        )
        assert flags.new_supplier is False

    def test_missing_dates_returns_false(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=date(2024, 1, 1),
        )
        assert flags.new_supplier is False


class TestRoundAmount:
    def test_exact_multiple_of_step(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=50_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.round_amount is True

    def test_non_multiple_not_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=50_001.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.round_amount is False

    def test_zero_amount_not_flagged(self) -> None:
        # Zero amount is excluded by the `> 0` guard.
        flags = evaluate_anomaly_flags(
            amount_eur=0.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.round_amount is False

    def test_negative_amount_not_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=-100_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.round_amount is False

    def test_amount_at_step_boundary(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=float(ROUND_AMOUNT_STEP),
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.round_amount is True


class TestSingleBid:
    def test_mapa_above_threshold_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=100_000.0,
            duration_months=12,
            procedure_code=SINGLE_BID_PROCEDURE_CODE,
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.single_bid is True

    def test_mapa_at_threshold_not_flagged(self) -> None:
        # The rule is strictly > threshold.
        flags = evaluate_anomaly_flags(
            amount_eur=float(SINGLE_BID_MIN_EUR),
            duration_months=12,
            procedure_code=SINGLE_BID_PROCEDURE_CODE,
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.single_bid is False

    def test_ao_ouvert_above_threshold_not_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=100_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.single_bid is False

    def test_mapa_below_threshold_not_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=SINGLE_BID_MIN_EUR - 1,
            duration_months=12,
            procedure_code=SINGLE_BID_PROCEDURE_CODE,
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.single_bid is False


class TestCeasedSupplier:
    def test_inactive_supplier_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=False,
            notification_date=None,
        )
        assert flags.ceased_supplier is True

    def test_active_supplier_not_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.ceased_supplier is False

    def test_unknown_status_not_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=12,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=None,
            notification_date=None,
        )
        assert flags.ceased_supplier is False


class TestDurationOutlier:
    def test_at_threshold_not_flagged(self) -> None:
        # Rule is strictly > 120 months.
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=DURATION_OUTLIER_MONTHS,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.duration_outlier is False

    def test_above_threshold_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=DURATION_OUTLIER_MONTHS + 1,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.duration_outlier is True

    def test_none_duration_not_flagged(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=10_000.0,
            duration_months=None,
            procedure_code="AO_OUVERT",
            supplier_creation_date=None,
            supplier_is_active=True,
            notification_date=None,
        )
        assert flags.duration_outlier is False


class TestFlagAggregation:
    def test_multiple_flags_accumulate(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=200_000.0,        # round + > single_bid threshold
            duration_months=180,         # duration_outlier
            procedure_code="MAPA",       # single_bid
            supplier_creation_date=date(2024, 1, 1),
            supplier_is_active=False,    # ceased_supplier
            notification_date=date(2024, 2, 1),  # new_supplier
        )
        assert flags.as_list == [
            "new_supplier",
            "round_amount",
            "single_bid",
            "ceased_supplier",
            "duration_outlier",
        ]
        assert bool(flags) is True

    def test_no_flags_yields_empty_list(self) -> None:
        flags = evaluate_anomaly_flags(
            amount_eur=12_345.0,
            duration_months=24,
            procedure_code="AO_OUVERT",
            supplier_creation_date=date(2000, 1, 1),
            supplier_is_active=True,
            notification_date=date(2024, 6, 1),
        )
        assert flags.as_list == []
        assert bool(flags) is False

    def test_dataclass_is_frozen(self) -> None:
        flags = AnomalyFlags(False, False, False, False, False)
        try:
            flags.new_supplier = True  # type: ignore[misc]
        except Exception:
            return
        raise AssertionError("AnomalyFlags should be frozen / immutable")