from decimal import Decimal

import pytest

from core.agtype import parse_agtype

# Real outputs captured from AGE 1.6.0
VERTEX = '{"id": 844424930131969, "label": "Person", "properties": {"pid": "p1"}}::vertex'
EDGE = (
    '{"id": 1125899906842625, "label": "KNOWS", "end_id": 844424930131970, '
    '"start_id": 844424930131969, "properties": {"w": 1}}::edge'
)


def test_vertex():
    v = parse_agtype(VERTEX)
    assert v == {"id": 844424930131969, "label": "Person", "properties": {"pid": "p1"}}


def test_edge():
    e = parse_agtype(EDGE)
    assert e["start_id"] == 844424930131969 and e["properties"] == {"w": 1}


def test_path():
    p = parse_agtype(f"[{VERTEX}, {EDGE}, {VERTEX}]::path")
    assert [x["label"] for x in p] == ["Person", "KNOWS", "Person"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [('"p1"', "p1"), ("104", 104), ("[20, 40]", [20, 40]), ("true", True), ("null", None)],
)
def test_scalars(raw, expected):
    assert parse_agtype(raw) == expected


def test_none_is_sql_null():
    assert parse_agtype(None) is None


def test_numeric_is_exact():
    assert parse_agtype("1.5::numeric") == Decimal("1.5")


def test_annotation_inside_string_is_kept():
    raw = '{"id": 1, "label": "N", "properties": {"note": "a::vertex \\" b::edge"}}::vertex'
    assert parse_agtype(raw)["properties"]["note"] == 'a::vertex " b::edge'


def test_unknown_annotation_rejected():
    with pytest.raises(ValueError):
        parse_agtype("1::banana")
