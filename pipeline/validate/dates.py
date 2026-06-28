"""Date validation and fallback for DECP records.

Rules (per requirements FR-VA-04):
- Reject contracts where `dateNotification` is in the future or more than
  5 years before `DECP_START_DATE`.
- When `dateNotification` is missing, substitute `datePublicationDonnees`.
- Both dates must be ISO-8601 (YYYY-MM-DD); malformed values → None.

Note: We never filter on `datePublicationDonnees` for validity — it's used only
as a fallback, since the source data shows it can be very old (e.g. 2003) even
on recent records (likely a publishing-system quirk).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Final

DEFAULT_START_DATE: Final[date] = date(2020, 1, 1)


@dataclass(frozen=True)
class DateCheck:
    """Result of validating a notification date."""

    value: date | None
    reason: str | None  # 'future_date' | 'too_old' | 'unparseable' | 'substituted' | None
    substituted: bool


def _parse_iso(value: object) -> date | None:
    """Parse an ISO-8601 date (YYYY-MM-DD). Returns None on any failure."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def coalesce_date(
    notification: object,
    publication: object,
    start_date: date = DEFAULT_START_DATE,
    today: date | None = None,
) -> DateCheck:
    """Choose the effective notification date, applying fallback + validation.

    Parameters
    ----------
    notification
        Raw `dateNotification` value (string or None).
    publication
        Raw `datePublicationDonnees` value (used as fallback when notification
        is missing or unparseable).
    start_date
        Earliest acceptable notification date. Defaults to 2020-01-01.
    today
        Override for "today" (useful for tests). Defaults to `date.today()`.

    Examples
    --------
    >>> coalesce_date("2023-03-01", "2003-06-16").value
    datetime.date(2023, 3, 1)
    >>> coalesce_date(None, "2023-03-01").value
    datetime.date(2023, 3, 1)
    >>> coalesce_date(None, "2023-03-01").substituted
    True
    >>> coalesce_date("2099-01-01", None).reason
    'future_date'
    """
    if today is None:
        today = date.today()

    notif = _parse_iso(notification)
    pub = _parse_iso(publication)

    if notif is not None:
        return _validate(notif, start_date, today, substituted=False)

    if pub is not None:
        # Even though pub may predate start_date, we accept it as a fallback
        # since the original notification is unparseable/missing.
        return _validate(pub, start_date, today, substituted=True, allow_too_old=True)

    return DateCheck(value=None, reason="unparseable", substituted=False)


def _validate(
    value: date,
    start_date: date,
    today: date,
    *,
    substituted: bool,
    allow_too_old: bool = False,
) -> DateCheck:
    if value > today:
        return DateCheck(value=None, reason="future_date", substituted=substituted)

    if not allow_too_old and value < start_date:
        return DateCheck(value=None, reason="too_old", substituted=substituted)

    reason = "substituted" if substituted else None
    return DateCheck(value=value, reason=reason, substituted=substituted)


def validate_notification_date(
    value: object,
    start_date: date = DEFAULT_START_DATE,
    today: date | None = None,
) -> DateCheck:
    """Validate a `dateNotification` value directly (no fallback).

    Useful when the caller wants to check the original notification date
    without applying the publication fallback.
    """
    if today is None:
        today = date.today()

    parsed = _parse_iso(value)
    if parsed is None:
        return DateCheck(value=None, reason="unparseable", substituted=False)
    return _validate(parsed, start_date, today, substituted=False)
