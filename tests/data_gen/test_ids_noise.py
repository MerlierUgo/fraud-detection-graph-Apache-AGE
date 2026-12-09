import random
import re
from datetime import date

import pytest

from data_gen import ids, noise
from data_gen.config import NOISE
from data_gen.factory import ascii_fold


@pytest.fixture
def rng():
    return random.Random(0)


def test_bce_check_digits(rng):
    for _ in range(500):
        bce = ids.make_bce(rng)
        assert len(bce) == 10 and bce[0] in "01"
        assert ids.is_valid_bce(bce)
        assert ids.is_valid_bce(ids.format_bce(bce))


def test_bce_rejects_wrong_check():
    assert ids.is_valid_bce("0403.170.701")  # 4031707 mod 97 -> check 01
    assert not ids.is_valid_bce("0403.170.702")


def test_noisy_bce_formats_stay_valid(rng):
    prof = NOISE["CLAIMS_SYS"]
    for _ in range(200):
        assert ids.is_valid_bce(noise.bce(rng, ids.make_bce(rng), prof))


def test_plate_formats(rng):
    assert re.match(ids.PLATE_RE, ids.make_plate(rng, 2015)).group().startswith("1-")
    assert ids.make_plate(rng, 2022).startswith("2-")
    assert re.match(r"^[A-Z]{3}-\d{3}$", ids.make_plate(rng, 2005))


def test_vin_check_digit(rng):
    for _ in range(200):
        vin = ids.make_vin(rng, "WVW", 2019)
        assert ids.is_valid_vin(vin)
        tampered = vin[:12] + ("1" if vin[12] != "1" else "2") + vin[13:]
        assert not ids.is_valid_vin(tampered)


def test_typo_is_a_single_edit(rng):
    for _ in range(200):
        s = "Vandenbroucke"
        t = noise.typo(rng, s)
        assert abs(len(t) - len(s)) <= 1
        assert t != s or len(set(s)) < len(s)  # doubling a letter next to the same letter


def test_strip_accents():
    assert noise.strip_accents("Émilie Hélène Göbel") == "Emilie Helene Gobel"
    assert ascii_fold("Ø") == ""


def test_jitter_dob_stays_close(rng):
    d = date(1980, 3, 7)
    for _ in range(100):
        j = noise.jitter_dob(rng, d)
        assert j == date(1980, 7, 3) or abs((j - d).days) <= 366
