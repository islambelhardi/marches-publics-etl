"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def make_valid_siret(prefix: str = "1234567890123") -> str:
    """Compute a Luhn-valid 14-digit SIRET from a 13-digit prefix.

    Uses the standard ISO 7812 / INSEE convention: weights 1, 2, 1, 2, ...
    starting from the rightmost digit (the check digit), with `n -= 9` applied
    when `2*n > 9`. The check digit is chosen so the total sum is divisible by 10.

    When the check digit is appended at position 14 (rightmost), it occupies
    position 1 in the right-to-left scan with weight 1. The 13 prefix chars
    then occupy positions 2..14, with weights:
      - prefix position 1 (leftmost) -> R2L position 14 -> weight 2
      - prefix position 2            -> R2L position 13 -> weight 1
      - prefix position 3            -> R2L position 12 -> weight 2
      - ...
    So: prefix chars at ODD 1-indexed positions get weight 2 in the full scan.
    """
    assert len(prefix) == 13 and prefix.isdigit(), "need 13 digits"
    partial_sum = 0
    for i, ch in enumerate(prefix, start=1):
        n = int(ch)
        if i % 2 == 1:  # odd position in prefix -> weight 2 in full R2L scan
            n *= 2
            if n > 9:
                n -= 9
        partial_sum += n
    # Check digit at full R2L position 1, weight 1.
    # Total = partial_sum + check_digit must be ≡ 0 mod 10.
    check = (10 - partial_sum % 10) % 10
    return prefix + str(check)


# Pre-computed valid SIRETs for use across tests.
VALID_SIRET_A = make_valid_siret("7328293200007")
VALID_SIRET_B = make_valid_siret("2543007590002")
VALID_SIRET_C = make_valid_siret("1234567890123")


@pytest.fixture(scope="session")
def valid_sirets() -> dict[str, str]:
    """A handful of Luhn-valid SIRETs for tests."""
    return {
        "a": VALID_SIRET_A,
        "b": VALID_SIRET_B,
        "c": VALID_SIRET_C,
    }


@pytest.fixture(scope="session")
def sample_decp_path() -> Path:
    """Path to the small DECP sample used across tests."""
    return FIXTURES_DIR / "decp_sample.json"


@pytest.fixture(scope="session")
def sample_decp_data(sample_decp_path: Path) -> dict:
    """Loaded sample DECP JSON as a dict."""
    import orjson

    return orjson.loads(sample_decp_path.read_bytes())


@pytest.fixture
def tmp_duckdb(tmp_path: Path) -> Path:
    """A throwaway DuckDB file path under tmp."""
    return tmp_path / "warehouse.duckdb"
