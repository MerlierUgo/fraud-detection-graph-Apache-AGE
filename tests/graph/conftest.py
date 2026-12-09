from __future__ import annotations

import pytest

from core.config import Role
from core.db import age_session


@pytest.fixture(scope="session")
def graph_run(er_run):
    """Rebuild the graph once per session, on top of the ER run."""
    from graph.__main__ import main

    code = main([])
    assert code in (0, 2), f"graph_load exited with {code}"
    return code


@pytest.fixture
def conn(graph_run):
    with age_session(Role.PIPELINE, autocommit=True) as c:
        yield c
