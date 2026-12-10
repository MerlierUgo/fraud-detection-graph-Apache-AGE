"""Profile a generated run: volumes, fraud mix, distributions, observed noise.

python -m data_gen.profile [RUN_DIR]     (default: most recent run in data/generated)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from data_gen.ids import PLATE_RE
from data_gen.noise import strip_accents
from data_gen.writer import read_run

BCE_DOTTED = r"^[01]\d{3}\.\d{3}\.\d{3}$"


def latest_run(root: Path = Path("data/generated")) -> Path:
    runs = sorted(root.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime)
    if not runs:
        raise SystemExit("No generated run found: run `make seed` first.")
    return runs[-1].parent


def _norm(s: pd.Series) -> pd.Series:
    return s.fillna("").map(lambda x: strip_accents(x).casefold().strip())


def profile(t: dict[str, pd.DataFrame]) -> str:
    out: list[str] = []
    w = out.append

    w("== Volumes")
    for name, df in t.items():
        w(f"  {name:28s} {len(df):8d}")

    claims = t["stg.cl_claim"].drop_duplicates("claim_number", keep="last")
    labels = t["truth.claim_label"]
    w("\n== Fraud")
    w(
        f"  fraudulent claims: {labels.is_fraud.sum()} / {len(labels)} "
        f"({labels.is_fraud.mean():.1%})"
    )
    inj = t["truth.injected_patterns"]
    inj = inj.assign(n_claims=inj.claim_ids.map(lambda s: len(json.loads(s))))
    for (code, ptype), g in inj.groupby(["scenario_code", "pattern_type"]):
        w(f"  {code:6s} {ptype:24s} instances={len(g):3d} claims={g.n_claims.sum():4d}")
    traps = t["truth.legit_traps"]
    w(
        "  legit traps: "
        + ", ".join(
            f"{code}/{ptype}={len(g)}"
            for (code, ptype), g in traps.groupby(["scenario_code", "pattern_type"])
        )
    )

    w("\n== Claims")
    by_type = claims.groupby("incident_type").amount_claimed.agg(["count", "median"])
    for itype, row in by_type.iterrows():
        w(f"  {itype:16s} n={int(row['count']):5d} median={row['median']:9.0f} EUR")
    months = pd.to_datetime(claims.occurrence_date).dt.month
    winter, summer = months.isin([12, 1, 2]).sum(), months.isin([6, 7, 8]).sum()
    w(f"  seasonality: winter={winter} summer={summer} ratio={winter / max(summer, 1):.2f}")
    delay = (pd.to_datetime(claims.report_date) - pd.to_datetime(claims.occurrence_date)).dt.days
    w(f"  report delay days: median={delay.median():.0f} p90={delay.quantile(0.9):.0f}")
    w("  status: " + ", ".join(f"{k}={v}" for k, v in claims.status.value_counts().items()))

    w("\n== Observed noise (source vs golden)")
    em = t["truth.entity_map"]
    gp = t["truth.golden_person"].set_index("person_id")
    for table, key in (
        ("stg.pa_party", "party_id"),
        ("stg.cl_claim_party", "claim_party_id"),
        ("stg.crm_application", "application_id"),
    ):
        src = t[table].drop_duplicates(key, keep="last")
        m = em[(em.source_table == table) & (em.entity_type == "person")][
            ["source_key", "golden_id"]
        ]
        j = src.merge(m, left_on=key, right_on="source_key").merge(
            gp, left_on="golden_id", right_index=True, suffixes=("", "_g")
        )
        name_diff = (_norm(j.last_name) != _norm(j.last_name_g)) | (
            _norm(j.first_name) != _norm(j.first_name_g)
        )
        dob_missing = j.birth_date.isna()
        dob_diff = ~dob_missing & (pd.to_datetime(j.birth_date) != pd.to_datetime(j.birth_date_g))
        w(
            f"  {table:22s} name differs={name_diff.mean():5.1%}  "
            f"dob missing={dob_missing.mean():5.1%}  "
            f"dob differs={dob_diff.mean():5.1%}"
        )
    pa_dupes = (
        em[(em.source_table == "stg.pa_party") & (em.entity_type == "person")]
        .groupby("golden_id")
        .size()
    )
    w(f"  persons with >1 POLICY_ADMIN party id: {(pa_dupes > 1).sum()}")
    plates = pd.concat([t["stg.pa_vehicle"].plate, t["stg.cl_claim_vehicle"].plate]).dropna()
    w(f"  plates not in canonical 1-ABC-123 format: {(~plates.str.match(PLATE_RE)).mean():.1%}")
    bce = t["stg.cl_claim"].loc[lambda d: d.garage_name.notna(), "garage_bce"]
    w(
        f"  garage BCE missing={bce.isna().mean():.1%}  "
        f"not dotted format={(~bce.dropna().str.match(BCE_DOTTED)).mean():.1%}"
    )
    return "\n".join(out)


def main(argv: list[str]) -> int:
    run_dir = Path(argv[0]) if argv else latest_run()
    print(f"Run: {run_dir}\n")
    print(profile(read_run(run_dir)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
