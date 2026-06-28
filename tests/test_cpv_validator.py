"""Unit tests for `pipeline.validate.cpv`."""

from __future__ import annotations

import pytest

from pipeline.validate.cpv import normalize_cpv


class TestNormalizeCpv:
    def test_eight_digit_passthrough(self) -> None:
        result = normalize_cpv("90500000")
        assert result.code == "90500000"
        assert result.reason is None

    def test_hyphenated_nine_digits(self) -> None:
        result = normalize_cpv("90500000-2")
        assert result.code == "90500000"
        assert result.reason == "cpv_normalized"

    def test_nine_digits_no_hyphen(self) -> None:
        result = normalize_cpv("905000002")
        assert result.code == "90500000"
        assert result.reason == "cpv_normalized"

    def test_short_invalid(self) -> None:
        result = normalize_cpv("1234")
        assert result.code is None
        assert result.reason == "cpv_invalid_length"

    def test_none_input(self) -> None:
        result = normalize_cpv(None)
        assert result.code is None
        assert result.reason == "cpv_null"

    def test_empty_string(self) -> None:
        result = normalize_cpv("")
        assert result.code is None
        assert result.reason == "cpv_null"

    def test_only_hyphen(self) -> None:
        result = normalize_cpv("-")
        assert result.code is None
        assert result.reason == "cpv_null"

    def test_non_digit(self) -> None:
        result = normalize_cpv("9050a000-2")
        assert result.code is None
        assert result.reason == "cpv_invalid_length"

    def test_too_long(self) -> None:
        result = normalize_cpv("1234567890")
        assert result.code is None
        assert result.reason == "cpv_invalid_length"

    def test_truthy(self) -> None:
        assert bool(normalize_cpv("90500000")) is True
        assert bool(normalize_cpv(None)) is False

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("45000000", "45000000"),
            ("71311300", "71311300"),
            ("45223220", "45223220"),
            ("33651600", "33651600"),
            ("45210000-7", "45210000"),
            ("33000000-0", "33000000"),
            ("45421000-4", "45421000"),
        ],
    )
    def test_observed_decp_codes(self, raw: str, expected: str) -> None:
        result = normalize_cpv(raw)
        assert result.code == expected
