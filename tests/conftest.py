from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from core.config import Role
from core.db import age_session, connect, create_graph, drop_graph


@pytest.fixture(scope="session")
def _db_available() -> None:
    try:
        with age_session(Role.PIPELINE) as conn:
            conn.execute("SELECT 1")
    except psycopg.OperationalError as exc:
        pytest.exit(f"Database unreachable ({exc}). Run `make up` first.", returncode=1)


@pytest.fixture
def pipeline_conn(_db_available: None) -> Iterator[psycopg.Connection]:
    """AGE-ready connection with the pipeline role (autocommit: each statement stands alone)."""
    with age_session(Role.PIPELINE, autocommit=True) as conn:
        yield conn


@pytest.fixture
def tmp_graph(pipeline_conn: psycopg.Connection) -> Iterator[str]:
    """A throw-away graph, dropped after the test."""
    name = f"test_{uuid.uuid4().hex[:10]}"
    create_graph(pipeline_conn, name, if_not_exists=False)
    try:
        yield name
    finally:
        drop_graph(pipeline_conn, name)


@pytest.fixture(scope="session")
def vault(_db_available):
    """Rebuild the vault from whatever world is in stg (seeding dev data if stg is empty).

    Like tests/data_gen/test_load.py, this REPLACES the vault content of the database.
    """
    from vault.__main__ import main

    with connect(Role.PIPELINE) as conn:
        has_stg = conn.execute("SELECT to_regclass('stg.load_control') IS NOT NULL").fetchone()[0]
        if has_stg:
            has_stg = conn.execute("SELECT count(*) FROM stg.load_control").fetchone()[0] > 0
    if not has_stg:
        from data_gen.__main__ import main as seed

        assert seed(["--profile", "dev"]) == 0
    code = main(["--rebuild"])
    assert code in (0, 2), f"vault_load exited with {code}"
    return code


@pytest.fixture(scope="session")
def er_run(vault):
    """Run the ER job on the vault (seeding first if stg predates the street register).

    Session-wide: shared by tests/er (quality) and tests/graph (the graph is loaded from er.*).
    """
    from er.__main__ import main

    with connect(Role.PIPELINE) as conn:
        has_register = conn.execute(
            "SELECT to_regclass('ext.street_register') IS NOT NULL"
        ).fetchone()[0]
    if not has_register:
        from data_gen.__main__ import main as seed
        from vault.__main__ import main as vault_main

        assert seed(["--profile", "dev"]) == 0
        assert vault_main(["--rebuild"]) in (0, 2)
    code = main([])
    assert code in (0, 2), f"er_resolve exited with {code}"
    return code


@pytest.fixture(scope="session")
def graph_run(er_run):
    """Rebuild the graph once per session, on top of the ER run.

    Session-wide: shared by tests/graph, tests/backtest and tests/scenarios.
    """
    from graph.__main__ import main

    code = main([])
    assert code in (0, 2), f"graph_load exited with {code}"
    return code


@pytest.fixture
def graph_conn(graph_run) -> Iterator[psycopg.Connection]:
    """AGE-ready PIPELINE connection on the freshly built graph (what scenarios use)."""
    with age_session(Role.PIPELINE, autocommit=True) as c:
        yield c


@pytest.fixture
def admin_conn(graph_run) -> Iterator[psycopg.Connection]:
    """AGE-ready ADMIN connection: the only role that may read `truth` (back-test)."""
    with age_session(Role.ADMIN, autocommit=True) as c:
        yield c
