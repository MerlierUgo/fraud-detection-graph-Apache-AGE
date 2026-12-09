"""CLI: python -m data_gen [--profile dev|full] [--seed 42] [--n-claims N] [--fraud-rate F]
                          [--out DIR] [--no-load]

Exit codes follow the project convention: 0 OK, 1 blocking error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from data_gen.config import PROFILES, GenConfig


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m data_gen", description="Generate the synthetic dataset."
    )
    p.add_argument("--profile", choices=sorted(PROFILES), default="dev")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--n-claims", type=int, default=None)
    p.add_argument("--fraud-rate", type=float, default=None)
    p.add_argument("--out", type=Path, default=None, help="output root (default data/generated)")
    p.add_argument(
        "--no-load", action="store_true", help="write files only, do not load PostgreSQL"
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        cfg = GenConfig.from_profile(
            args.profile,
            seed=args.seed,
            n_claims=args.n_claims,
            fraud_rate=args.fraud_rate,
            out_dir=args.out,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    from data_gen.run import generate

    print(
        f"Generating profile={args.profile} n_claims={cfg.n_claims} "
        f"fraud_rate={cfg.fraud_rate} seed={cfg.seed}"
    )
    result = generate(cfg)
    n_fraud = sum(c.is_fraud for c in result.world.claims.values())
    print(
        f"  world: {len(result.world.persons)} persons, {len(result.world.policies)} policies, "
        f"{len(result.world.claims)} claims ({n_fraud} fraudulent)"
    )
    print(f"  files: {result.run_dir}  dataset_sha256={result.dataset_sha256[:16]}...")
    if not args.no_load:
        from data_gen.load import load_tables

        counts = load_tables(result.tables, result.control)
        print(f"  loaded {sum(counts.values())} rows into {len(counts)} tables (stg / ext / truth)")
    timings = ", ".join(f"{k} {v:.1f}s" for k, v in result.timings.items())
    print(f"Done ({timings})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
