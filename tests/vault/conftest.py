from __future__ import annotations

import pytest

from core.config import Role
from core.db import connect


@pytest.fixture
def conn(vault):
    with connect(Role.PIPELINE, autocommit=True) as c:
        yield c
