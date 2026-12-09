"""Same seed => byte-identical dataset, even across processes with different hash seeds."""

import os
import subprocess
import sys

import pytest

from data_gen.config import GenConfig
from data_gen.run import generate

SNIPPET = (
    "from data_gen.config import GenConfig; from data_gen.run import generate; "
    "print(generate(GenConfig(n_claims=400, seed={seed}), write=False).dataset_sha256)"
)


def _hash_in_subprocess(seed: int, hashseed: str) -> str:
    env = {**os.environ, "PYTHONHASHSEED": hashseed}
    out = subprocess.run(
        [sys.executable, "-c", SNIPPET.format(seed=seed)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


@pytest.mark.slow
def test_same_seed_same_dataset_across_processes():
    assert _hash_in_subprocess(7, "1") == _hash_in_subprocess(7, "12345")


def test_different_seed_different_dataset():
    a = generate(GenConfig(n_claims=400, seed=1), write=False).dataset_sha256
    b = generate(GenConfig(n_claims=400, seed=2), write=False).dataset_sha256
    assert a != b


def test_write_run_manifest(tmp_path):
    cfg = GenConfig(n_claims=400, seed=3, out_dir=tmp_path)
    res = generate(cfg)
    manifest = (res.run_dir / "manifest.json").read_text()
    assert res.dataset_sha256 in manifest
    assert (res.run_dir / "stg" / "cl_claim.parquet").exists()
    assert any((res.run_dir / "inbound" / "friss").glob("friss_*.csv"))


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        GenConfig(n_claims=10)
    with pytest.raises(ValueError):
        GenConfig(fraud_rate=0.9)
