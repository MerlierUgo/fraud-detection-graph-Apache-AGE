from __future__ import annotations

import pytest

from data_gen.config import GenConfig
from data_gen.run import GenResult, generate


@pytest.fixture(scope="session")
def gen() -> GenResult:
    """The default dev dataset (seed 42), generated once per test session, in memory."""
    return generate(GenConfig(), write=False)


@pytest.fixture(scope="session")
def world(gen):
    return gen.world


@pytest.fixture(scope="session")
def tables(gen):
    return gen.tables
