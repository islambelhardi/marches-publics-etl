"""Amount normalization for DECP contract values.

Some publishers submit amounts in centimes rather than euros. The detection rule:
- If `montant > 50_000_000` for a single contract, divide by 100.
  (A 50M€ single contract is implausibly large for the bulk of public procurement
  at the sub-threshold level, so any value above this is almost certainly cents.)
- Negative amounts are quarantined to None (logged for review).

The validator returns a structured result so callers can record the original
value and reason in the data quality log.
"""

from __future__ import annotations

from dataclasses import dataclass

CENT_THRESHOLD = 50_000_000.0


@dataclass(frozen=True)
class AmountCheck:
    """Result of normalizing a contract amount."""

    amount: float | None
    original: float | None
    reason: str | None  # 'cents_converted' | 'negative_quarantine' | 'non_numeric' | None


def normalize_amount(value: object) -> AmountCheck:
    """Normalize an amount to euros.

    Parameters
    ----------
    value
        Raw value from the DECP record. Accepts int, float, or string; other
        types (None, list, dict) are rejected.

    Examples
    --------
    >>> normalize_amount(75_000_000).amount
    750000.0
    >>> normalize_amount(75_000_000).reason
    'cents_converted'
    >>> normalize_amount(234_024.21).amount
    234024.21
    >>> normalize_amount(-100).amount is None
    True
    >>> normalize_amount(-100).reason
    'negative_quarantine'
    >>> normalize_amount(None).amount is None
    True
    """
    if value is None:
        return AmountCheck(amount=None, original=None, reason=None)

    try:
        original = float(value)
    except (TypeError, ValueError):
        return AmountCheck(amount=None, original=None, reason="non_numeric")

    if original < 0:
        return AmountCheck(amount=None, original=original, reason="negative_quarantine")

    if original > CENT_THRESHOLD:
        return AmountCheck(
            amount=original / 100.0,
            original=original,
            reason="cents_converted",
        )

    return AmountCheck(amount=original, original=original, reason=None)
