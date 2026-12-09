"""Loading into PostgreSQL: idempotent, DDL == generated columns, roles enforced."""

import psycopg
import pytest

from core.config import Role
from core.db import connect
from data_gen.load import load_tables

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def loaded(gen, _db_available):
    # loading twice must leave exactly one copy (DROP/CREATE + COPY)
    load_tables(gen.tables, gen.control)
    return load_tables(gen.tables, gen.control)


def test_counts_match(loaded):
    with connect(Role.DATAGEN) as conn:
        for name, n in loaded.items():
            schema, table = name.split(".")
            (db_n,) = conn.execute(f'SELECT count(*) FROM "{schema}"."{table}"').fetchone()
            assert db_n == n, name


def test_load_control_identifies_the_world(loaded, gen):
    with connect(Role.PIPELINE) as conn:
        rows = conn.execute("SELECT dataset_sha256, seed FROM stg.load_control").fetchall()
    assert rows == [(gen.dataset_sha256, gen.world.cfg.seed)]


def test_pipeline_reads_stg_and_ext_not_truth(loaded):
    with connect(Role.PIPELINE) as conn:
        assert conn.execute("SELECT count(*) FROM stg.cl_claim").fetchone()[0] > 0
        assert conn.execute("SELECT count(*) FROM ext.graydon_company").fetchone()[0] > 0
    with connect(Role.PIPELINE) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT count(*) FROM truth.claim_label")


def test_admin_can_backtest(loaded):
    with connect(Role.ADMIN) as conn:
        (n,) = conn.execute("SELECT count(*) FROM truth.claim_label WHERE is_fraud").fetchone()
        assert n > 0
