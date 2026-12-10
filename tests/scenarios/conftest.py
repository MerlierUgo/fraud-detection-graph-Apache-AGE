"""Harness of the scenario tests (tests/scenarios/test_scNN_*.py).

Each scenario test does:

    def test_sc03(scenario_eval):
        ev = scenario_eval(sc03_shared_address)
        assert not ev.missed        # every injected SC03 pattern is flagged
        assert not ev.trap_hits     # no legit SC03 trap is

`scenario_eval` runs the scenario with the PIPELINE role (what the job will use), then
scores its hits against the truth with the ADMIN role (backtest.scenario_eval). While the
scenario raises NotImplementedError the test is an expected failure (marker `learning`),
like the ER rules of phase 3.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from types import ModuleType

import pytest

from backtest.mapping import load_key_map
from backtest.scenario_eval import Evaluation, evaluate
from backtest.truth import load_truth
from scenarios.base import Hit


@pytest.fixture(scope="session")
def as_of(graph_run) -> date:
    """A realistic cut-off: the last monthly extract loaded in the vault."""
    from core.config import Role
    from core.db import connect

    with connect(Role.PIPELINE) as conn:
        (d,) = conn.execute("SELECT max(load_dts)::date FROM raw_vault.hub_claim").fetchone()
    return d


def run_or_xfail(module: ModuleType, conn, as_of: date) -> list[Hit]:
    try:
        hits = module.run(conn, as_of=as_of)
    except NotImplementedError:
        pytest.xfail(f"learning: {module.CODE} not implemented yet (scenarios/, user's part)")
    assert all(isinstance(h, Hit) for h in hits), "run() must return scenarios.base.Hit"
    assert {h.scenario_code for h in hits} <= {module.CODE}
    assert {h.entity_type for h in hits} <= set(module.ENTITY_TYPES)
    return hits


@pytest.fixture
def scenario_eval(graph_conn, admin_conn, as_of) -> Callable[[ModuleType], Evaluation]:
    def _eval(module: ModuleType) -> Evaluation:
        hits = run_or_xfail(module, graph_conn, as_of)
        records = load_truth(admin_conn, module.CODE)
        assert any(r.kind == "fraud" for r in records), f"no injected {module.CODE} pattern"
        return evaluate(module.CODE, hits, records, load_key_map(admin_conn))

    return _eval
