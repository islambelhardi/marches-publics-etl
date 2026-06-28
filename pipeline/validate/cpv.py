"""CPV (Common Procurement Vocabulary) code normalization.

CPV codes in DECP are sometimes stored with a trailing hyphenated check digit
(e.g. "90500000-2"). The base code is always 8 digits; the check digit is the
9th.

Rules (per requirements FR-VA-03):
- Strip hyphens.
- If the result is 9 digits, truncate to the first 8.
- If the result is 8 digits, keep as-is.
- Any other length (including None) → (None, reason).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CpvCheck:
    """Result of normalizing a CPV code."""

    code: str | None
    reason: str | None  # 'cpv_normalized' | 'cpv_invalid_length' | 'cpv_null'

    def __bool__(self) -> bool:
        return self.code is not None


def normalize_cpv(value: str | None) -> CpvCheck:
    """Normalize a CPV code from DECP.

    Examples
    --------
    >>> normalize_cpv("90500000-2").code
    '90500000'
    >>> normalize_cpv("90500000-2").reason
    'cpv_normalized'
    >>> normalize_cpv("90500000").code
    '90500000'
    >>> normalize_cpv("905000002").code  # 9 digits, no hyphen
    '90500000'
    >>> normalize_cpv("1234").code is None
    True
    >>> normalize_cpv(None).reason
    'cpv_null'
    """
    if value is None:
        return CpvCheck(code=None, reason="cpv_null")

    cleaned = value.strip().replace("-", "")
    if not cleaned:
        return CpvCheck(code=None, reason="cpv_null")

    if not cleaned.isdigit():
        return CpvCheck(code=None, reason="cpv_invalid_length")

    if len(cleaned) == 8:
        return CpvCheck(code=cleaned, reason=None)

    if len(cleaned) == 9:
        # The 9th digit is the check digit; truncate.
        return CpvCheck(code=cleaned[:8], reason="cpv_normalized")

    return CpvCheck(code=None, reason="cpv_invalid_length")
