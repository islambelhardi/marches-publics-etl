"""Unit tests for `pipeline.validate.amount`."""

from __future__ import annotations

import pytest

from pipeline.validate.amount import CENT_THRESHOLD, normalize_amount


class TestNormalAmounts:
    def test_typical_value(self) -> None:
        result = normalize_amount(234_024.21)
        assert result.amount == 234_024.21
        assert result.original == 234_024.21
        assert result.reason is None

    def test_just_above_threshold(self) -> None:
        # Just below the cent threshold
        result = normalize_amount(50_000_000)
        assert result.amount == 50_000_000
        assert result.reason is None

    def test_integer(self) -> None:
        result = normalize_amount(100_000)
        assert result.amount == 100_000.0

    def test_string_parsable(self) -> None:
        result = normalize_amount("12345.67")
        assert result.amount == 12_345.67

    def test_zero(self) -> None:
        result = normalize_amount(0)
        assert result.amount == 0.0
        assert result.reason is None


class TestCentsDetection:
    def test_typical_cents(self) -> None:
        result = normalize_amount(75_000_000)
        assert result.amount == 750_000.0
        assert result.original == 75_000_000
        assert result.reason == "cents_converted"

    def test_just_above_threshold(self) -> None:
        result = normalize_amount(CENT_THRESHOLD + 1)
        assert result.reason == "cents_converted"
        assert result.amount == (CENT_THRESHOLD + 1) / 100

    def test_huge_value(self) -> None:
        result = normalize_amount(30_000_000_000)
        assert result.reason == "cents_converted"
        assert result.amount == 300_000_000.0


class TestQuarantine:
    def test_negative_amount(self) -> None:
        result = normalize_amount(-100)
        assert result.amount is None
        assert result.original == -100
        assert result.reason == "negative_quarantine"

    def test_zero_is_not_negative(self) -> None:
        # Zero is valid, not quarantined.
        result = normalize_amount(0)
        assert result.amount == 0.0
        assert result.reason is None


class TestBadInput:
    def test_none(self) -> None:
        result = normalize_amount(None)
        assert result.amount is None
        assert result.original is None

    def test_unparseable_string(self) -> None:
        result = normalize_amount("not-a-number")
        assert result.amount is None
        assert result.reason == "non_numeric"

    def test_list_input(self) -> None:
        result = normalize_amount([1, 2, 3])
        assert result.amount is None
        assert result.reason == "non_numeric"

    def test_dict_input(self) -> None:
        result = normalize_amount({"a": 1})
        assert result.amount is None
        assert result.reason == "non_numeric"


class TestRealDecpValues:
    """Spot-check against amounts observed in the snapshot."""

    @pytest.mark.parametrize(
        "value",
        [234_024.21, 200_000.00, 7_646_630.46, 50_000.00, 12.50],
    )
    def test_normal_values_pass_through(self, value: float) -> None:
        result = normalize_amount(value)
        assert result.reason is None
        assert result.amount == value
