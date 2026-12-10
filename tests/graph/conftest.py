from __future__ import annotations

import pytest

from core.config import Role
from core.db import age_session


@pytest.fixture
def conn(graph_run):
    with age_session(Role.PIPELINE, autocommit=True) as c:
        yield c
