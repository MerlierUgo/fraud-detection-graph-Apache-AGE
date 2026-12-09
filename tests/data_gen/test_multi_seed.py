"""The world-level checks must hold for any seed, not just 42 (catches lucky draws)."""

import inspect

import pytest

from data_gen.config import GenConfig
from data_gen.patterns import PATTERN_TYPES
from data_gen.world import build_world
from tests.data_gen import test_patterns, test_world


def _world_checks():
    for mod in (test_patterns, test_world):
        for name, fn in inspect.getmembers(mod, inspect.isfunction):
            if name.startswith("test_") and list(inspect.signature(fn).parameters) == ["world"]:
                yield fn


@pytest.mark.slow
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_world_checks_hold_for_other_seeds(seed):
    world = build_world(GenConfig(seed=seed))
    failures = []
    for check in _world_checks():
        try:
            check(world)
        except AssertionError as exc:
            failures.append(f"{check.__name__}: {exc}")
    for ptype in PATTERN_TYPES:
        try:
            test_patterns.test_every_pattern_present_with_fraud_claims(world, ptype)
        except AssertionError as exc:
            failures.append(f"{ptype}: {exc}")
    assert not failures, "\n".join(failures)
