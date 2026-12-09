"""ER pipeline (Claude's part): standardisation, addresses, blocking, vehicles, companies."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.db


def one(conn, sql, *args):
    return conn.execute(sql, args or None).fetchone()[0]


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("er.std_name('D''Hondt')", "D HONDT"),
        ("er.std_name(' Jean-Pierre  Chloé ')", "JEAN PIERRE CHLOE"),
        ("er.std_phone('0495/50.44.24')", "+32495504424"),
        ("er.std_phone('0032 495 50 44 24')", "+32495504424"),
        ("er.std_phone('+32 495 50 44 24')", "+32495504424"),
        ("er.std_street('R. du Marché')", "RUE DU MARCHE"),
        ("er.std_street('ADOLPHE MAXSTR.')", "ADOLPHE MAXSTRAAT"),
        ("er.house_number('41C')", "41C"),
        ("er.house_box('12 bte 3', NULL)", "3"),
        ("er.house_box('12/03', NULL)", "3"),
        ("er.house_box('12', '01')", "1"),
        ("er.std_company_name('Car Service Leduc SRL')", "CAR SERVICE LEDUC"),
    ],
)
def test_standardisation(conn, expr, expected):
    assert one(conn, f"SELECT {expr}") == expected


def test_brussels_street_spellings_share_one_key(conn):
    pc, fr, nl = conn.execute(
        "SELECT postcode, er.std_street(street_fr), er.std_street(street_nl) "
        "FROM ext.street_register WHERE street_fr <> street_nl ORDER BY street_id LIMIT 1"
    ).fetchone()
    keys = conn.execute(
        "SELECT DISTINCT street_key FROM er.street_alias "
        "WHERE postcode = %s AND street_std IN (%s, %s)",
        (pc, fr, nl),
    ).fetchall()
    assert len(keys) == 1


def test_job_succeeds_or_warns(er_run):
    assert er_run in (0, 2)


def test_every_party_mention_has_a_person(conn):
    assert one(conn, "SELECT count(*) FROM er.person_mention") == one(
        conn, "SELECT count(*) FROM er.person_xref"
    )


def test_blocking_recall(er_report):
    assert er_report.extra["person_blocking_recall"] >= 0.99


def test_addresses(er_report):
    for level in ("address (dwelling)", "address (building)"):
        s = er_report.scores[level]
        assert s.precision >= 0.99 and s.recall >= 0.99, level
    assert er_report.extra["address_unit_coverage"] >= 0.9


def test_vehicles(er_report):
    s = er_report.scores["vehicle"]
    assert s.precision >= 0.99 and s.recall >= 0.98


def test_garages_and_experts(er_report):
    assert er_report.extra["garage_coverage"] >= 0.95
    assert er_report.extra["garage_wrong"] == 0
    s = er_report.scores["expert"]
    assert s.precision == 1.0 and s.recall == 1.0


XREF_HASH = (
    "SELECT md5(string_agg(vehicle_hk || vehicle_id, ',' ORDER BY vehicle_hk)) FROM er.vehicle_xref"
)


def test_ids_are_deterministic(conn, er_run):
    from er.__main__ import main

    before = one(conn, XREF_HASH)
    assert main([]) in (0, 2)
    assert one(conn, XREF_HASH) == before


def test_er_code_never_imports_the_generator():
    """data_gen knows the truth: ER must find links on its own."""
    for path in Path("er").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(n.split(".")[0] == "data_gen" for n in names), path
