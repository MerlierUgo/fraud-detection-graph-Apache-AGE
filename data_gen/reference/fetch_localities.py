"""Download the Belgian postcode / locality reference into data_gen/reference/be_localities.csv.

    python data_gen/reference/fetch_localities.py [--force]

The list is NOT versioned in git: its publisher (bpost, via the Opendatasoft dataset
`georef-belgium-postal-codes`, geometry © NGI-IGN) states no explicit licence for reuse or
redistribution. Each user downloads it locally for personal, non-commercial use.
"""

from __future__ import annotations

import csv
import io
import re
import sys
import urllib.request
from pathlib import Path

URL = (
    "https://public.opendatasoft.com/api/explore/v2.1/catalog/datasets/"
    "georef-belgium-postal-codes/exports/csv?delimiter=%3B&select="
    "postcode,smun_name_fr,smun_name_nl,mun_name_fr,mun_name_nl,reg_name_fr,prov_name_fr,"
    "smun_off_language,geo_point_2d"
)
TARGET = Path(__file__).parent / "be_localities.csv"
FIELDS = ["postcode", "locality_fr", "locality_nl", "municipality_fr", "municipality_nl",
          "region", "province", "official_language", "lat", "lon"]  # fmt: skip


def _first(value: str) -> str:
    # multi-valued fields come back as JSON-ish lists in some exports: keep the first value
    return value.strip("[]\"' ").split('", "')[0] if value.startswith("[") else value


def transform(raw: str) -> list[dict]:
    rows = []
    for r in csv.DictReader(io.StringIO(raw.lstrip("﻿")), delimiter=";"):
        if not r["geo_point_2d"] or not re.fullmatch(r"[1-9]\d{3}", r["postcode"] or ""):
            continue  # special codes: administrations, 612 = Saint-Nicolas, ...
        lat, lon = (float(x) for x in r["geo_point_2d"].split(","))
        rows.append({
            "postcode": r["postcode"],
            "locality_fr": _first(r["smun_name_fr"]), "locality_nl": _first(r["smun_name_nl"]),
            "municipality_fr": _first(r["mun_name_fr"]),
            "municipality_nl": _first(r["mun_name_nl"]),
            "region": _first(r["reg_name_fr"]), "province": _first(r["prov_name_fr"]),
            "official_language": _first(r["smun_off_language"]),
            "lat": round(lat, 5), "lon": round(lon, 5),
        })  # fmt: skip
    rows.sort(key=lambda r: (r["postcode"], r["locality_fr"] or r["locality_nl"]))
    return rows


def main(argv: list[str]) -> int:
    if TARGET.exists() and "--force" not in argv:
        print(f"{TARGET} already present (use --force to download again)")
        return 0
    print(f"Downloading Belgian localities from {URL.split('?')[0]} ...")
    with urllib.request.urlopen(URL, timeout=120) as resp:  # noqa: S310 - fixed https URL
        rows = transform(resp.read().decode("utf-8"))
    if len(rows) < 1000:
        print(f"error: only {len(rows)} localities received", file=sys.stderr)
        return 1
    with open(TARGET, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} localities to {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
