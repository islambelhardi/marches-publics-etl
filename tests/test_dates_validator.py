"""Unit tests for `pipeline.validate.dates`."""

from __future__ import annotations

from datetime import date

from pipeline.validate.dates import (
    DEFAULT_START_DATE,
    coalesce_date,
    validate_notification_date,
)

TODAY = date(2026, 6, 27)


class TestCoalesceDate:
    def test_valid_notification(self) -> None:
        result = coalesce_date("2024-05-15", "2024-06-01", today=TODAY)
        assert result.value == date(2024, 5, 15)
        assert result.substituted is False
        assert result.reason is None

    def test_fallback_to_publication(self) -> None:
        result = coalesce_date(None, "2024-05-15", today=TODAY)
        assert result.value == date(2024, 5, 15)
        assert result.substituted is True
        assert result.reason == "substituted"

    def test_fallback_when_notification_unparseable(self) -> None:
        result = coalesce_date("not-a-date", "2024-05-15", today=TODAY)
        assert result.value == date(2024, 5, 15)
        assert result.substituted is True

    def test_future_date_rejected(self) -> None:
        result = coalesce_date("2099-01-01", None, today=TODAY)
        assert result.value is None
        assert result.reason == "future_date"

    def test_too_old_rejected(self) -> None:
        result = coalesce_date("2019-12-31", None, today=TODAY)
        assert result.value is None
        assert result.reason == "too_old"

    def test_start_date_boundary(self) -> None:
        # Exactly start_date should be accepted (>= start_date).
        result = coalesce_date("2020-01-01", None, today=TODAY)
        assert result.value == date(2020, 1, 1)
        assert result.reason is None

    def test_both_none(self) -> None:
        result = coalesce_date(None, None, today=TODAY)
        assert result.value is None
        assert result.reason == "unparseable"

    def test_both_unparseable(self) -> None:
        result = coalesce_date("bad", "also-bad", today=TODAY)
        assert result.value is None
        assert result.reason == "unparseable"

    def test_publication_fallback_even_if_old(self) -> None:
        # Per requirements: when falling back to publication, accept even
        # very old dates since the original notification is broken.
        result = coalesce_date(None, "2003-06-16", today=TODAY)
        assert result.value == date(2003, 6, 16)
        assert result.substituted is True

    def test_fallback_publication_future_rejected(self) -> None:
        # Even fallback dates that are in the future get rejected.
        result = coalesce_date(None, "2099-01-01", today=TODAY)
        assert result.value is None
        assert result.reason == "future_date"


class TestValidateNotificationDate:
    def test_valid(self) -> None:
        result = validate_notification_date("2024-05-15", today=TODAY)
        assert result.value == date(2024, 5, 15)
        assert result.substituted is False

    def test_none(self) -> None:
        result = validate_notification_date(None, today=TODAY)
        assert result.value is None
        assert result.reason == "unparseable"

    def test_unparseable(self) -> None:
        result = validate_notification_date("garbage", today=TODAY)
        assert result.value is None
        assert result.reason == "unparseable"

    def test_future_rejected(self) -> None:
        result = validate_notification_date("2099-01-01", today=TODAY)
        assert result.reason == "future_date"

    def test_too_old_rejected(self) -> None:
        result = validate_notification_date("2010-01-01", today=TODAY)
        assert result.reason == "too_old"

    def test_default_start_date(self) -> None:
        assert date(2020, 1, 1) == DEFAULT_START_DATE
