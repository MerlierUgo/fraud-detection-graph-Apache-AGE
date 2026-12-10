"""graph/viz.py: neighbourhood drawing (development tool). No fraud-pattern query here."""

from __future__ import annotations

import json

import pytest

from graph import viz
from graph.model import NODES


# ------------------------------------------------------------------ helpers
def _v(vid, label, **props):
    return {"id": vid, "label": label, "properties": props}


def _e(eid, label, start, end, **props):
    return {"id": eid, "label": label, "start_id": start, "end_id": end, "properties": props}


def fake_step(edges, calls=None):
    """What the two directed hop queries return on a small in-memory graph."""
    vertices = {}
    for e in edges:
        for vid in (e["start_id"], e["end_id"]):
            vertices.setdefault(vid, _v(vid, "Person"))

    def step(ids):
        if calls is not None:
            calls.append(sorted(ids))
        out = [(e, vertices[e["end_id"]]) for e in edges if e["start_id"] in ids]
        inc = [(e, vertices[e["start_id"]]) for e in edges if e["end_id"] in ids]
        return out + inc

    return vertices, step


# ------------------------------------------------------------------ query text
@pytest.mark.parametrize("spec", NODES, ids=lambda s: s.label)
def test_start_query_inlines_only_model_constants(spec):
    assert viz.start_query(spec.label) == (
        f"MATCH (s:{spec.label}) WHERE s.{spec.key} = $id RETURN s"
    )


def test_hop_queries_are_directed_and_parameterised():
    # undirected (s)-[e]-(b) joins with an OR: no index, no hash join (docs/age_notes.md)
    assert viz.HOP_QUERIES == (
        "MATCH (s)-[e]->(b) WHERE id(s) IN $ids RETURN e, b",
        "MATCH (s)<-[e]-(b) WHERE id(s) IN $ids RETURN e, b",
    )


def test_unknown_label_rejected():
    with pytest.raises(KeyError):
        viz.start_query("Claim) DETACH DELETE (x")


# ------------------------------------------------------------------ expand (pure)
@pytest.mark.parametrize("hops", [0, 4, -1, "2"])
def test_hops_outside_range_rejected(hops):
    vertices, step = fake_step([])
    with pytest.raises(ValueError):
        viz.expand(_v(1, "Person"), hops, step)


def test_expand_walks_hop_by_hop_in_both_directions():
    # chain 1 -> 2 <- 3 -> 4 : directions mixed on purpose
    edges = [_e(12, "A", 1, 2), _e(32, "B", 3, 2), _e(34, "C", 3, 4)]
    calls = []
    vertices, step = fake_step(edges, calls)
    start = vertices[1]
    nb = viz.expand(start, 2, step)
    assert set(nb.vertices) == {1, 2, 3}
    assert set(nb.edges) == {12, 32}
    assert nb.hops == 2 and nb.skipped is None
    assert calls == [[1], [2]]  # each hop expands only the nodes first reached at the last one
    assert (nb.edges[32]["start_id"], nb.edges[32]["end_id"]) == (3, 2)  # stored direction kept
    assert set(viz.expand(start, 3, step).vertices) == {1, 2, 3, 4}


def test_expand_matches_an_undirected_variable_length_pattern():
    # triangle 1-2, 1-3, 2-3: from 1, the edge 2-3 lies on a path of length 2, not 1
    edges = [_e(12, "A", 1, 2), _e(13, "A", 1, 3), _e(23, "A", 2, 3)]
    vertices, step = fake_step(edges)
    assert set(viz.expand(vertices[1], 1, step).edges) == {12, 13}
    assert set(viz.expand(vertices[1], 2, step).edges) == {12, 13, 23}


def test_expand_isolated_start():
    _, step = fake_step([])
    start = _v(7, "Claim", claim_number="CL-7")
    nb = viz.expand(start, 3, step)
    assert nb.vertices == {7: start} and nb.edges == {} and nb.skipped is None


def test_a_hop_is_drawn_whole_or_not_at_all():
    # 1 - 2, then 2 is a hub with 8 more neighbours
    edges = [_e(12, "A", 1, 2)] + [_e(100 + i, "A", 2, i) for i in range(3, 11)]
    vertices, step = fake_step(edges)
    nb = viz.expand(vertices[1], 2, step, max_nodes=5)
    assert set(nb.vertices) == {1, 2} and set(nb.edges) == {12}
    assert nb.hops == 1 and nb.skipped == (2, 10)
    assert "Hop 2 not drawn" in viz.skipped_message(nb)
    # the first hop is always drawn, even past the limit
    nb = viz.expand(vertices[2], 1, step, max_nodes=3)
    assert len(nb.vertices) == 10 and nb.skipped is None


# ------------------------------------------------------------------ style and text
def test_every_node_label_has_a_distinct_style_and_legend_glyph():
    assert set(viz.STYLE) == {n.label for n in NODES}
    assert len(set(viz.STYLE.values())) == len(viz.STYLE)  # (colour, shape) unique per label
    # a colour shared by two labels never comes with the same shape
    for _, shape in viz.STYLE.values():
        assert shape in viz.GLYPH  # the legend draws the real shape


def test_tooltip_puts_key_first_and_formats_values():
    v = _v(1, "Person", last_name="VOS", person_id="abc", domains=["CL", "PA"], rsr_listed=True)
    assert viz.tooltip(v).splitlines() == [
        "Person",
        "person_id: abc",
        "domains: CL, PA",
        "last_name: VOS",
        "rsr_listed: yes",
    ]


def test_caption_per_label_and_truncation():
    assert viz.caption(_v(1, "Person", first_name="Anne", last_name="VOS")) == "Anne VOS"
    assert viz.caption(_v(2, "Vehicle", plates=["1ABC123"], make="VW")) == "1ABC123"
    assert viz.caption(_v(3, "Claim", claim_number="CL-1")) == "CL-1"
    address = {"id": 4, "label": "Address", "properties": {"label": "x" * 50}}
    assert viz.caption(address) == "x" * 31 + "…"
    assert viz.caption(_v(5, "Policy")) == "5"  # no key property: fall back to the graph id
    assert (
        viz.caption(_v(6, "LegalParty", bce_number="0123", name="Garage Dupont")) == "Garage Dupont"
    )
    assert viz.caption(_v(7, "Broker", broker_code="BR1", broker_name="ASSUR")) == "ASSUR"
    expert = _v(8, "Person", person_id="EXP-h", first_name="D", last_name="NAVEZ")
    assert viz.caption(expert) == "D NAVEZ"
    building = {"id": 9, "label": "Building", "properties": {"label": "RUE X 1 1000"}}
    assert viz.caption(building) == "RUE X 1 1000"
    assert viz.caption(_v(10, "Application", application_number="APP1")) == "APP1"


def test_output_path_is_sanitised():
    out = viz.output_path("Person", "a/b\\c..d", 2)
    assert out.parent == viz.OUT_DIR
    assert out.name == "person_a_b_c__d_2h.html"


def test_cli_needs_exactly_one_start(capsys):
    with pytest.raises(SystemExit):
        viz.parse_args([])
    with pytest.raises(SystemExit):
        viz.parse_args(["--claim", "CL-1", "--person", "x"])
    with pytest.raises(SystemExit):
        viz.parse_args(["--claim", "CL-1", "--hops", "4"])
    args = viz.parse_args(["--claim", "CL-1"])
    assert args.start_Claim == "CL-1" and args.hops == 2
    assert viz.parse_args(["--broker", "BR1"]).start_Broker == "BR1"  # one option per label


def test_rendered_page_is_standalone_and_utf8_safe():
    start = _v(1, "Person", person_id="Zoë-1", first_name="Zoë", last_name="DE BACKER")
    claim = _v(2, "Claim", claim_number="CL-1")
    edge = _e(10, "INVOLVED_IN", 1, 2, role="driver")
    nb = viz.Neighbourhood(start, {1: start, 2: claim}, {10: edge}, 1, skipped=(2, 4000))
    net = viz.build_network(nb.start, nb.vertices, nb.edges)
    page = viz.render_html(net, viz.header_html(nb, 2), viz.table_html(start, nb.vertices))
    assert json.dumps("Zoë DE BACKER") in page  # node data: JSON, non-ASCII escaped by pyvis
    assert "Person Zoë-1 : 2 hop(s)" in page  # our header: raw UTF-8 (file written as UTF-8)
    # keys are copyable as plain text in the node table (tooltips vanish on mouse-out)
    assert '<td class="key">Zoë-1</td>' in page
    assert '<td class="key">CL-1</td>' in page
    assert page.index("viz-table") > page.index("mynetwork")  # table under the graph
    assert "Hop 2 not drawn" in page
    assert "cdn.jsdelivr" not in page and "bootstrap" not in page
    assert "vis.Network" in page  # vis-network is inlined


# ------------------------------------------------------------------ db
@pytest.mark.db
def test_viz_end_to_end(conn, tmp_path, capsys):
    from core.db import cypher

    (claim,) = cypher(conn, "MATCH (c:Claim)<-[:INVOLVED_IN]-() RETURN c.claim_number LIMIT 1")[0]
    out = tmp_path / "claim.html"
    assert viz.main(["--claim", claim, "--hops", "2", "--out", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    assert f"Claim {claim} : 2 hop(s)" in page
    assert "INVOLVED_IN" in page

    nb = viz.fetch(conn, "Claim", claim, 2)
    assert nb.start["properties"]["claim_number"] == claim
    assert {v["label"] for v in nb.vertices.values()} >= {"Claim", "Person"}
    for e in nb.edges.values():  # every edge drawn joins two drawn nodes
        assert e["start_id"] in nb.vertices and e["end_id"] in nb.vertices


@pytest.mark.db
def test_hop_by_hop_walk_equals_variable_length_pattern(conn):
    """The directed hop-by-hop walk returns the same nodes and edges as the (slower)
    undirected variable-length pattern it replaces."""
    from core.db import cypher

    (claim,) = cypher(conn, "MATCH (c:Claim)<-[:INVOLVED_IN]-() RETURN c.claim_number LIMIT 1")[0]
    nb = viz.fetch(conn, "Claim", claim, 2)
    paths = cypher(
        conn,
        "MATCH p = (s:Claim)-[*1..2]-() WHERE s.claim_number = $id RETURN p",
        {"id": claim},
    )
    vle_vertices = {el["id"] for (p,) in paths for el in p[0::2]}
    vle_edges = {el["id"] for (p,) in paths for el in p[1::2]}
    assert set(nb.vertices) == vle_vertices | {nb.start["id"]}
    assert set(nb.edges) == vle_edges


@pytest.mark.db
def test_viz_unknown_start(conn, capsys):
    assert viz.main(["--claim", "CL-DOES-NOT-EXIST"]) == 1
    assert "No Claim" in capsys.readouterr().err
