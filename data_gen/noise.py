"""Data-quality noise applied when projecting golden entities into source records.

All functions take an explicit `random.Random` so the projection is reproducible.
They model *how* real systems degrade data — this is what entity resolution will undo.
"""

from __future__ import annotations

import random
import re
import unicodedata
from datetime import date, timedelta

from data_gen.config import NoiseProfile
from data_gen.ids import format_bce
from data_gen.model import Address, Identity

_KEYBOARD_NEIGHBOURS = {
    "a": "zqs", "z": "aes", "e": "zrd", "r": "etf", "t": "ryg", "y": "tuh", "u": "yij", "i": "uok",
    "o": "ipl", "p": "om", "q": "asw", "s": "qdz", "d": "sfe", "f": "dgr", "g": "fht", "h": "gjy",
    "j": "hku", "k": "jli", "l": "kmo", "m": "lp", "w": "xs", "x": "wcd", "c": "xvf", "v": "cbg",
    "b": "vnh", "n": "bmj",
}  # fmt: skip


def hit(rng: random.Random, p: float) -> bool:
    return p > 0 and rng.random() < p


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def typo(rng: random.Random, s: str) -> str:
    """One keyboard error: neighbour substitution, deletion, doubling or transposition."""
    if len(s) < 4:
        return s
    i = rng.randint(1, len(s) - 2)
    op = rng.choice(["sub", "del", "dup", "swap"])
    if op == "sub":
        low = s[i].lower()
        if low not in _KEYBOARD_NEIGHBOURS:
            return s[:i] + s[i + 1 :]
        rep = rng.choice(_KEYBOARD_NEIGHBOURS[low])
        return s[:i] + (rep.upper() if s[i].isupper() else rep) + s[i + 1 :]
    if op == "del":
        return s[:i] + s[i + 1 :]
    if op == "dup":
        return s[:i] + s[i] + s[i:]
    return s[:i] + s[i + 1] + s[i] + s[i + 2 :]


def jitter_dob(rng: random.Random, d: date) -> date:
    choice = rng.choice(["day", "swap", "year"])
    if choice == "swap" and d.day <= 12 and d.day != d.month:
        return date(d.year, d.day, d.month)
    if choice == "year":
        try:
            return d.replace(year=d.year + rng.choice([-1, 1]))
        except ValueError:  # 29 Feb
            return d - timedelta(days=1)
    return d + timedelta(days=rng.choice([-1, 1]))


def format_phone(rng: random.Random, phone: str) -> str:
    """Canonical golden phone is 04xxyyyyyy."""
    n = phone[1:]  # 4xxyyyyyy
    return rng.choice(
        [
            phone,
            f"+32 {n[:3]} {n[3:5]} {n[5:7]} {n[7:]}",
            f"0{n[:3]}/{n[3:5]}.{n[5:7]}.{n[7:]}",
            f"0032{n}",
            f"0{n[:3]} {n[3:5]} {n[5:7]} {n[7:]}",
        ]
    )


def _case(
    rng: random.Random, s: str | None, prof: NoiseProfile, *, upper: bool, accents: bool
) -> str | None:
    if s is None:
        return None
    if accents:
        s = strip_accents(s)
    return s.upper() if upper else s


def person_fields(
    rng: random.Random, ident: Identity, prof: NoiseProfile, *, missing_dob_factor: float = 1.0
) -> dict:
    first, last, dob = ident.first_name, ident.last_name, ident.birth_date
    if hit(rng, prof.typo):
        if rng.random() < 0.5:
            first = typo(rng, first)
        else:
            last = typo(rng, last)
    if hit(rng, prof.swap_names):
        first, last = last, first
    if dob and hit(rng, prof.dob_jitter):
        dob = jitter_dob(rng, dob)
    if hit(rng, min(1.0, prof.missing_dob * missing_dob_factor)):
        dob = None
    upper, accents = hit(rng, prof.uppercase), hit(rng, prof.strip_accents)
    phone = (
        None
        if (ident.phone is None or hit(rng, prof.missing_phone))
        else format_phone(rng, ident.phone)
    )
    email = None if (ident.email is None or hit(rng, prof.missing_email)) else ident.email
    if email and rng.random() < 0.1:
        email = email.upper() if rng.random() < 0.3 else email.capitalize()
    return {
        "first_name": _case(rng, first, prof, upper=upper, accents=accents),
        "last_name": _case(rng, last, prof, upper=upper, accents=accents),
        "birth_date": dob,
        "phone": phone,
        "email": email,
    }


_ABBREVIATIONS = [
    (r"^Rue ", "R. "),
    (r"^Avenue ", "Av. "),
    (r"^Chaussée ", "Ch. "),
    (r"^Boulevard ", "Bd "),
    (r"^Place ", "Pl. "),
    (r"straat$", "str."),
    (r"steenweg$", "stwg."),
    (r"laan$", "ln."),
]


def address_fields(
    rng: random.Random, addr: Address, lang: str, prof: NoiseProfile, *, prefix: str = ""
) -> dict:
    loc = addr.locality
    if loc.language == "BI":
        if hit(rng, prof.other_language):
            lang = "NL" if lang == "FR" else "FR"
        street = addr.street_nl if lang == "NL" else addr.street_fr
    else:
        lang = loc.language
        street = addr.street_fr  # monolingual: both hold the local name
    if hit(rng, prof.street_abbreviation):
        for pattern, repl in _ABBREVIATIONS:
            new = re.sub(pattern, repl, street)
            if new != street:
                street = new
                break
    city = (
        loc.municipality_name(lang)
        if hit(rng, prof.municipality_instead_of_locality)
        else loc.locality_name(lang)
    )
    number, box = addr.house_number, addr.box
    if box and hit(rng, prof.missing_box):
        box = None
    if box and hit(rng, prof.box_in_house_number):
        sep = rng.choice([" bte ", "/", " bus ", " b", " boîte "])
        number, box = f"{number}{sep}{box}", None
    upper, accents = hit(rng, prof.uppercase), hit(rng, prof.strip_accents)
    return {
        f"{prefix}street": _case(rng, street, prof, upper=upper, accents=accents),
        f"{prefix}house_number": number,
        f"{prefix}box": box,
        f"{prefix}postcode": loc.postcode,
        f"{prefix}city": _case(rng, city, prof, upper=upper, accents=accents),
    }


_LOOKALIKE = {"O": "0", "0": "O", "I": "1", "1": "I", "B": "8", "8": "B", "S": "5", "5": "S"}


def _lookalike_typo(rng: random.Random, s: str) -> str:
    idx = [i for i, c in enumerate(s) if c in _LOOKALIKE]
    if not idx:
        return typo(rng, s)
    i = rng.choice(idx)
    return s[:i] + _LOOKALIKE[s[i]] + s[i + 1 :]


def plate(rng: random.Random, value: str, prof: NoiseProfile) -> str:
    if hit(rng, prof.plate_typo):
        value = _lookalike_typo(rng, value)
    if hit(rng, prof.plate_format):
        compact = value.replace("-", "")
        value = rng.choice([compact, value.replace("-", " "), value.lower(), compact.lower()])
    return value


def vin(rng: random.Random, value: str, prof: NoiseProfile) -> str:
    if hit(rng, prof.vin_typo):
        return _lookalike_typo(rng, value) if rng.random() < 0.7 else value[:-1]
    return value


def bce(rng: random.Random, canonical: str, prof: NoiseProfile) -> str:
    if not hit(rng, prof.bce_format):
        return format_bce(canonical)
    return rng.choice(
        [
            canonical,
            canonical.lstrip("0"),
            f"BE{canonical}",
            f"BE {format_bce(canonical)}",
            canonical[:4] + " " + canonical[4:7] + " " + canonical[7:],
        ]
    )
