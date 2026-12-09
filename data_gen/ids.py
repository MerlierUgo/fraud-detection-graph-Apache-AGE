"""Belgian-looking identifiers with their real check rules: BCE/KBO, plates, VIN."""

from __future__ import annotations

import random
import re
import string

# ---------------------------------------------------------------- BCE / KBO
# 10 digits, first digit 0 or 1. The last 2 digits are a check: 97 - (first 8 digits mod 97).
# Canonical form used in the golden world: "0123456749" (digits only).


def make_bce(rng: random.Random) -> str:
    base = (
        rng.randint(2_000_000, 9_999_999)
        if rng.random() < 0.95
        else rng.randint(10_000_000, 10_999_999)
    )
    return f"{base:08d}{97 - base % 97:02d}"


def is_valid_bce(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if len(digits) == 9:  # leading 0 dropped by a sloppy system
        digits = "0" + digits
    if len(digits) != 10 or digits[0] not in "01":
        return False
    base, check = int(digits[:8]), int(digits[8:])
    return check == 97 - base % 97


def format_bce(canonical: str) -> str:
    """Official display format: 0123.456.749."""
    return f"{canonical[:4]}.{canonical[4:7]}.{canonical[7:]}"


# ---------------------------------------------------------------- plates
# Belgian plates belong to the *owner*, not to the car: the same VIN gets a new plate when
# it changes hands, and an owner keeps a plate across cars. Format since 2010: 1-ABC-123
# (series 1 until ~2019, then 2). Before 2010: ABC-123.
_PLATE_LETTERS = "".join(c for c in string.ascii_uppercase if c not in "AEIOUQ")
PLATE_RE = re.compile(r"^[12]-[A-Z]{3}-\d{3}$")


def make_plate(rng: random.Random, issue_year: int) -> str:
    letters = "".join(rng.choice(_PLATE_LETTERS) for _ in range(3))
    digits = f"{rng.randint(0, 999):03d}"
    if issue_year < 2010:
        return f"{letters}-{digits}"
    series = "1" if issue_year < 2019 else "2"
    return f"{series}-{letters}-{digits}"


# ---------------------------------------------------------------- VIN
# 17 chars, no I/O/Q. Position 9 is a check digit (mandatory in North America, used by
# many European makers too): weighted sum of transliterated chars mod 11, 10 -> "X".
_VIN_CHARS = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"
_TRANSLIT = {
    **{str(d): d for d in range(10)},
    **dict(zip("ABCDEFGH", range(1, 9), strict=True)),
    **dict(zip("JKLMN", range(1, 6), strict=True)),
    "P": 7,
    "R": 9,
    **dict(zip("STUVWXYZ", range(2, 10), strict=True)),
}
_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
_YEAR_CODES = "ABCDEFGHJKLMNPRSTVWXY123456789"  # 30-year cycle starting 1980 / 2010
VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")


def vin_check_digit(vin: str) -> str:
    total = sum(_TRANSLIT[c] * w for c, w in zip(vin, _WEIGHTS, strict=True))
    r = total % 11
    return "X" if r == 10 else str(r)


def make_vin(rng: random.Random, wmi: str, model_year: int) -> str:
    vds = "".join(rng.choice(_VIN_CHARS) for _ in range(5))
    year = _YEAR_CODES[(model_year - 1980) % 30]
    plant = rng.choice(_VIN_CHARS)
    serial = f"{rng.randint(0, 999_999):06d}"
    draft = f"{wmi}{vds}0{year}{plant}{serial}"
    return draft[:8] + vin_check_digit(draft) + draft[9:]


def is_valid_vin(vin: str) -> bool:
    return bool(VIN_RE.match(vin)) and vin[8] == vin_check_digit(vin)
