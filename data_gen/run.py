"""End-to-end generation: golden world -> sources -> external mocks -> truth -> disk."""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import pandas as pd

from data_gen.config import GenConfig
from data_gen.external import friss_files, project_external
from data_gen.model import World
from data_gen.sources import Projector
from data_gen.truth import truth_frames
from data_gen.writer import dataset_hash, write_run


@dataclass
class GenResult:
    world: World
    tables: dict[str, pd.DataFrame]
    run_dir: Path | None
    timings: dict[str, float]

    @cached_property
    def dataset_sha256(self) -> str:
        return dataset_hash(self.tables)

    @property
    def control(self) -> dict:
        """Row for stg.load_control: which world is being loaded."""
        cfg = self.world.cfg
        return {
            "dataset_sha256": self.dataset_sha256,
            "seed": cfg.seed,
            "n_claims": cfg.n_claims,
            "fraud_rate": cfg.fraud_rate,
        }


def generate(cfg: GenConfig, *, write: bool = True) -> GenResult:
    from data_gen.world import build_world  # local import: keeps `import data_gen.run` light

    timings: dict[str, float] = {}
    t = time.perf_counter()
    world = build_world(cfg)
    timings["world"] = time.perf_counter() - t

    t = time.perf_counter()
    proj = Projector(world)
    tables = proj.build()
    ext = project_external(world, proj)
    tables.update(ext)
    tables["truth.entity_map"] = proj.entity_map_frame()  # after external: includes their mappings
    tables.update(truth_frames(world))
    timings["projection"] = time.perf_counter() - t

    run_dir = None
    if write:
        t = time.perf_counter()
        run_dir = write_run(cfg, tables, friss_files(tables["ext.friss_daily"]))
        timings["write"] = time.perf_counter() - t
    return GenResult(world, dict(sorted(tables.items())), run_dir, timings)
