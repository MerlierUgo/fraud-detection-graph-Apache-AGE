"""Write a generated dataset to disk: one Parquet file per table + daily FRISS CSV files + manifest.

The manifest holds a SHA-256 per table, computed on a canonical CSV rendering (not on the
Parquet bytes, which embed writer metadata). Same seed => same hashes: that is the
reproducibility contract tested in tests/data_gen.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict
from datetime import date
from pathlib import Path

import pandas as pd

from data_gen.config import GenConfig


def table_hash(df: pd.DataFrame) -> str:
    return hashlib.sha256(df.to_csv(index=False, lineterminator="\n").encode("utf-8")).hexdigest()


def dataset_hash(
    tables: dict[str, pd.DataFrame], table_hashes: dict[str, str] | None = None
) -> str:
    table_hashes = table_hashes or {name: table_hash(df) for name, df in tables.items()}
    h = hashlib.sha256()
    for name in sorted(tables):
        h.update(f"{name}:{table_hashes[name]}\n".encode())
    return h.hexdigest()


def write_run(
    cfg: GenConfig, tables: dict[str, pd.DataFrame], friss: dict[date, pd.DataFrame]
) -> Path:
    run_dir = cfg.run_dir
    if run_dir.exists():
        shutil.rmtree(run_dir)
    for name, df in tables.items():
        schema, table = name.split(".")
        path = run_dir / schema / f"{table}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(path, index=False)
    inbound = run_dir / "inbound" / "friss"
    inbound.mkdir(parents=True, exist_ok=True)
    for day, df in friss.items():
        df.to_csv(inbound / f"friss_{day:%Y%m%d}.csv", index=False, sep=";", lineterminator="\n")

    config = {k: str(v) for k, v in asdict(cfg).items() if k != "noise"}
    hashes = {name: table_hash(df) for name, df in tables.items()}
    manifest = {
        "config": config,
        "dataset_sha256": dataset_hash(tables, hashes),
        "tables": {
            name: {"rows": len(df), "sha256": hashes[name]} for name, df in sorted(tables.items())
        },
        "friss_files": len(friss),
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return run_dir


def read_run(run_dir: Path) -> dict[str, pd.DataFrame]:
    return {
        f"{p.parent.name}.{p.stem}": pd.read_parquet(p) for p in sorted(run_dir.glob("*/*.parquet"))
    }
