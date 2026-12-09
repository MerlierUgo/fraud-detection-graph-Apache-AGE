"""ER test fixtures, and the `learning` marker for the user's part (er/person_rules.py).

While `score_pair` raises NotImplementedError, tests marked `learning` are reported as
xfail ("to do") instead of failing: the rest of `make test` stays meaningful. As soon as the
function returns something, they run for real.
"""

from __future__ import annotations

from datetime import date

import pytest

from core.config import Role
from core.db import connect
from er.model import PersonMention


def person_rules_implemented() -> bool:
    from er.person_rules import score_pair

    probe = PersonMention("a", "PA", "JEAN", "DUPONT", date(1980, 1, 1))
    try:
        score_pair(probe, probe)
    except NotImplementedError:
        return False
    except Exception:  # half-written rules: let their own tests fail, never break collection
        return True
    return True


def pytest_collection_modifyitems(config, items):
    learning = [i for i in items if i.get_closest_marker("learning")]
    if learning and not person_rules_implemented():
        mark = pytest.mark.xfail(
            reason="à faire : er/person_rules.score_pair (ta partie de la phase 3)", run=False
        )
        for item in learning:
            item.add_marker(mark)


@pytest.fixture(scope="session")
def er_report(er_run):
    from er.evaluate import evaluate

    return evaluate(examples=0)


@pytest.fixture
def conn(er_run):
    with connect(Role.PIPELINE, autocommit=True) as c:
        yield c
