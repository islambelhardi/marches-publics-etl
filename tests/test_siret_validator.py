"""Unit tests for `pipeline.validate.siret`."""

from __future__ import annotations

import pytest

from pipeline.validate.siret import check_siret, clean, is_valid_siret
from tests.conftest import make_valid_siret


class TestKnownValidSirets:
    """SIRETs that should pass Luhn (computed via `make_valid_siret`)."""

    @pytest.mark.parametrize(
        "prefix",
        [
            "7328293200007",
            "2543007590002",
            "1234567890123",
            "0000000000001",
            "1111111111111",
        ],
    )
    def test_valid_sirets_pass(self, prefix: str) -> None:
        siret = make_valid_siret(prefix)
        result = check_siret(siret)
        assert result.is_valid is True, f"{siret} should be valid"
        assert result.reason is None
        assert result.cleaned == siret


class TestKnownInvalidSirets:
    """SIRETs that fail validation for various reasons."""

    def test_luhn_failure(self) -> None:
        # Take a valid SIRET and flip the last digit to break Luhn.
        valid = make_valid_siret("1234567890123")
        last_digit = int(valid[-1])
        invalid = valid[:-1] + str((last_digit + 1) % 10)
        # Sanity: if flipping didn't break it (rare), try another digit.
        if check_siret(invalid).is_valid:
            invalid = valid[:-2] + str((int(valid[-2]) + 1) % 10) + valid[-1]
        result = check_siret(invalid)
        assert result.is_valid is False
        assert result.reason == "luhn_failed"

    def test_wrong_length_too_short(self) -> None:
        result = check_siret("123")
        assert result.is_valid is False
        assert result.reason == "wrong_length"

    def test_wrong_length_too_long(self) -> None:
        result = check_siret("1" * 15)
        assert result.is_valid is False
        assert result.reason == "wrong_length"

    def test_non_numeric_letters(self) -> None:
        # 14 chars but with letters -> non_numeric (length passes, digit check fails).
        result = check_siret("FR07912345678A")
        assert result.is_valid is False
        assert result.reason == "non_numeric"

    def test_short_with_letters_is_wrong_length(self) -> None:
        # "FR079" is 5 chars — fails on length first, never reaches digit check.
        result = check_siret("FR079")
        assert result.is_valid is False
        assert result.reason == "wrong_length"

    def test_non_numeric_mixed(self) -> None:
        result = check_siret("HRA 2")
        assert result.is_valid is False
        # 5 chars after stripping -> wrong_length
        assert result.reason in ("wrong_length", "non_numeric")

    def test_decp_observed_anomaly(self) -> None:
        # These are real values seen in decp-2026-06.json
        for siret in ["017871", "796820173", "352860639", "28600THOMASCHAVANES-PAYSAGISTECO"]:
            result = check_siret(siret)
            assert result.is_valid is False, siret


class TestEdgeCases:
    def test_none_input(self) -> None:
        result = check_siret(None)
        assert result.is_valid is False
        assert result.reason == "null"
        assert result.cleaned is None

    def test_empty_string(self) -> None:
        result = check_siret("")
        assert result.is_valid is False
        assert result.reason == "null"

    def test_whitespace_only(self) -> None:
        result = check_siret("   ")
        assert result.is_valid is False
        assert result.reason == "null"

    def test_whitespace_around_valid(self) -> None:
        valid = make_valid_siret("2543007590002")
        result = check_siret(f"  {valid}  ")
        assert result.is_valid is True
        assert result.cleaned == valid

    def test_internal_spaces(self) -> None:
        # "2543 0075 9000 27" — 14 digits with internal spaces -> wrong_length
        result = check_siret("2543 0075 9000 27")
        # After clean(): length is 16 (spaces not stripped from inside), so wrong_length
        assert result.is_valid is False

    def test_truthy_protocol(self) -> None:
        valid = check_siret(make_valid_siret("1234567890123"))
        invalid = check_siret("123")
        assert bool(valid) is True
        assert bool(invalid) is False


class TestIsValidSiret:
    def test_boolean_wrapper(self) -> None:
        valid = make_valid_siret("1234567890123")
        assert is_valid_siret(valid) is True
        assert is_valid_siret("123") is False
        assert is_valid_siret(None) is False


class TestClean:
    def test_strips_whitespace(self) -> None:
        valid = make_valid_siret("2543007590002")
        assert clean(f"  {valid}  ") == valid

    def test_none_input(self) -> None:
        assert clean(None) is None

    def test_empty_input(self) -> None:
        assert clean("") is None

    def test_whitespace_only(self) -> None:
        assert clean("   ") is None
