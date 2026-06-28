"""Pure-Python implementations of the anomaly rules used by `mart_anomalies`.

These mirror the SQL rules 1:1 so they can be unit-tested without spinning up
DuckDB. Keep them in sync with `dbt/models/marts/mart_anomalies.sql`.

Rules (FR-TR-06):
- new_supplier       -> supplier creation_date within 90 days of notification_date
- round_amount       -> amount_eur divisible by 10 000 with no remainder
- single_bid         -> procedure_code = 'MAPA' and amount_eur > 90 000
- ceased_supplier    -> supplier_is_active = false
- duration_outlier   -> duration_months > 120
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

NEW_SUPPLIER_WINDOW_DAYS = 90
ROUND_AMOUNT_STEP = 10_000
SINGLE_BID_MIN_EUR = 90_000
SINGLE_BID_PROCEDURE_CODE = "MAPA"
DURATION_OUTLIER_MONTHS = 120


@dataclass(frozen=True)
class AnomalyFlags:
    new_supplier: bool
    round_amount: bool
    single_bid: bool
    ceased_supplier: bool
    duration_outlier: bool

    @property
    def as_list(self) -> list[str]:
        """Names of all triggered flags, in canonical order."""
        out: list[str] = []
        if self.new_supplier:
            out.append("new_supplier")
        if self.round_amount:
            out.append("round_amount")
        if self.single_bid:
            out.append("single_bid")
        if self.ceased_supplier:
            out.append("ceased_supplier")
        if self.duration_outlier:
            out.append("duration_outlier")
        return out

    def __bool__(self) -> bool:
        return any(
            (
                self.new_supplier,
                self.round_amount,
                self.single_bid,
                self.ceased_supplier,
                self.duration_outlier,
            )
        )


def evaluate_anomaly_flags(
    *,
    amount_eur: float | None,
    duration_months: int | None,
    procedure_code: str | None,
    supplier_creation_date: date | None,
    supplier_is_active: bool | None,
    notification_date: date | None,
) -> AnomalyFlags:
    """Run each rule and return the per-flag booleans.

    Inputs mirror the columns read by `mart_anomalies.sql` from
    `mart_contracts` after joining the procedure taxonomy seed.
    """
    is_new_supplier = (
        supplier_creation_date is not None
        and notification_date is not None
        and 0 <= (notification_date - supplier_creation_date).days <= NEW_SUPPLIER_WINDOW_DAYS
    )

    is_round_amount = (
        amount_eur is not None
        and amount_eur > 0
        and (int(amount_eur) % ROUND_AMOUNT_STEP) == 0
    )

    is_single_bid = (
        procedure_code == SINGLE_BID_PROCEDURE_CODE
        and amount_eur is not None
        and amount_eur > SINGLE_BID_MIN_EUR
    )

    is_ceased_supplier = supplier_is_active is False

    is_duration_outlier = duration_months is not None and duration_months > DURATION_OUTLIER_MONTHS

    return AnomalyFlags(
        new_supplier=is_new_supplier,
        round_amount=is_round_amount,
        single_bid=is_single_bid,
        ceased_supplier=is_ceased_supplier,
        duration_outlier=is_duration_outlier,
    )


__all__ = [
    "AnomalyFlags",
    "evaluate_anomaly_flags",
    "NEW_SUPPLIER_WINDOW_DAYS",
    "ROUND_AMOUNT_STEP",
    "SINGLE_BID_MIN_EUR",
    "SINGLE_BID_PROCEDURE_CODE",
    "DURATION_OUTLIER_MONTHS",
]