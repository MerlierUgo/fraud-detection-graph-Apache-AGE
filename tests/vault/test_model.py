"""Vault metadata and DDL files agree (no database needed)."""

import re
from pathlib import Path

from vault.loader import batch_statements
from vault.model import HUBS, KEY_DOMAINS, SOURCES, expected_tables, link_defs

DDL = "\n".join(p.read_text(encoding="utf-8") for p in sorted(Path("sql/raw_vault").glob("*.sql")))


def test_every_model_table_has_ddl_and_back():
    in_ddl = set(re.findall(r"CREATE TABLE IF NOT EXISTS raw_vault\.(\w+)", DDL))
    assert in_ddl == set(expected_tables())


def test_one_satellite_per_source_and_hub_hash_names():
    sats = [s.table for src in SOURCES for s in src.sats]
    assert len(sats) == len(set(sats))
    assert all(h.hk == f"{h.name}_hk" for h in HUBS.values())


def test_every_key_domain_is_used():
    used = {k.domain for src in SOURCES for k in src.keys.values() if k.domain}
    assert used == set(KEY_DOMAINS)


def test_links_have_at_least_two_hubs():
    assert all(len(ld.hub_columns) >= 2 for ld in link_defs().values())


def test_statements_are_generated_in_dv_order():
    for src in SOURCES:
        kinds = [t.split("_")[0] for t, _ in batch_statements(src)]
        assert kinds == sorted(kinds, key=["hub", "link", "sat"].index), src.table
