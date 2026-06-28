"""SIRET validation using the INSEE Luhn mod-10 algorithm.

A SIRET is a 14-digit identifier. The validation:
1. Strip whitespace; if not 14 digits after stripping, invalid.
2. Apply Luhn mod-10: alternating weights 1,2,1,2,... over the digits.
   For any product > 9, sum its digits (or equivalently subtract 9).
3. The total must be divisible by 10.

Observed DECP issues covered:
- Non-numeric characters (e.g. "FR079", "28600THOMASCHAVANES-PAYSAGISTECO")
- Wrong length (e.g. "017871" — 6 digits; "352860639" — 9 digits)
- Spaces inside the value
- Luhn checksum failure on otherwise-valid 14-digit strings
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SiretCheck:
    """Result of validating a SIRET string."""

    is_valid: bool
    cleaned: str | None
    reason: str | None  # 'wrong_length' | 'non_numeric' | 'luhn_failed' | 'null'

    def __bool__(self) -> bool:  # truthy if valid
        return self.is_valid


def clean(value: str | None) -> str | None:
    """Strip whitespace. Returns None if input is None or empty."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def is_valid_siret(value: str | None) -> bool:
    """Simple boolean check. See `check_siret` for the detailed result."""
    return check_siret(value).is_valid


def check_siret(value: str | None) -> SiretCheck:
    """Validate a SIRET and return a structured result.

    Examples
    --------
    >>> check_siret("73282932000074").is_valid
    True
    >>> check_siret("73282932000075").reason
    'luhn_failed'
    >>> check_siret("123").reason
    'wrong_length'
    >>> check_siret("FR079").reason
    'non_numeric'
    >>> check_siret(None).reason
    'null'
    >>> check_siret("  25430075900027  ").is_valid
    True
    """
    cleaned = clean(value)
    if cleaned is None:
        return SiretCheck(is_valid=False, cleaned=None, reason="null")

    if len(cleaned) != 14:
        return SiretCheck(is_valid=False, cleaned=cleaned, reason="wrong_length")

    if not cleaned.isdigit():
        return SiretCheck(is_valid=False, cleaned=cleaned, reason="non_numeric")

    if not _luhn_ok(cleaned):
        return SiretCheck(is_valid=False, cleaned=cleaned, reason="luhn_failed")

    return SiretCheck(is_valid=True, cleaned=cleaned, reason=None)


def _luhn_ok(digits: str) -> bool:
    """Compute the Luhn mod-10 checksum. Returns True if divisible by 10.

    The standard ISO 7812 / INSEE convention: apply weights 1, 2, 1, 2, ...
    starting from the **rightmost** digit (the check digit, at position 1).
    For any product > 9, subtract 9 (equivalent to summing the digits).

    Examples
    --------
    >>> _luhn_ok("43394448500021")
    True
    >>> _luhn_ok("39929538500070")
    True
    """
    total = 0
    # Process from right to left. Position 1 (rightmost) gets weight 1.
    for i, ch in enumerate(reversed(digits), start=1):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0
