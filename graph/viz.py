"""Draw the neighbourhood of one node of the fraud graph as a standalone HTML page (pyvis).

    python -m graph.viz --claim CL-2023-000012 [--hops 2] [--open]
    python -m graph.viz --person <person_id> --hops 3

A development / exploration tool, not a pipeline job (no ops.job_runs). It shows what the
user asks for: every node and edge within `hops` edges of ONE start node, whatever the
direction. It never looks for fraud patterns (that is phase 5).

Query shape, measured on the full dev graph (docs/graph_model.md section 5, age_notes.md):
a breadth-first walk, ONE HOP AT A TIME, each hop being two DIRECTED queries
(``(s)-[e]->(b)`` and ``(s)<-[e]-(b)`` with ``WHERE id(s) IN $ids``): 1-4 s around the most
connected nodes. Both obvious alternatives are much slower in AGE 1.6:
* ``MATCH p = (s:L)-[*1..h]-()``: the walk itself is fast, but AGE joins the anonymous end
  node against every vertex of the graph, path by path (2-18 s);
* an undirected ``(s)-[e]-(b)``: the join condition becomes an OR, no index nor hash join
  applies (over 60 s).

Only constants are inlined in the Cypher text: the start label and key come from
graph/model.py. Values travel as ``$id`` / ``$ids``.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import webbrowser
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pyvis.network import Network

from core.db import age_session, check_identifier, cypher
from graph.model import NODES, node

HOPS = range(1, 4)  # 1..3: past 3 hops a neighbourhood is most of a component
MAX_NODES = 3_000  # a hop that would draw more is left out whole, and the page says so
HOP_QUERIES = (
    "MATCH (s)-[e]->(b) WHERE id(s) IN $ids RETURN e, b",
    "MATCH (s)<-[e]-(b) WHERE id(s) IN $ids RETURN e, b",
)
OUT_DIR = Path("reports/viz")
KEYS = {n.label: n.key for n in NODES}  # label -> business key property

# Colour follows the label, never its rank (validated categorical palette, light mode, slots
# taken in fixed order and never cycled). 10 labels for 8 hues: a hue is shared only inside a
# family (Address / Building, Policy / Application) and the shape always tells them apart.
# Identity is never colour alone: (colour, shape) is unique per label, and the legend draws
# both.
STYLE: dict[str, tuple[str, str]] = {
    "Person": ("#257de0", "dot"),
    "Claim": ("#f47230", "diamond"),
    "Policy": ("#00b894", "square"),
    "Vehicle": ("#f2a600", "triangle"),
    "Address": ("#ee7fac", "hexagon"),
    "Building": ("#ee7fac", "square"),
    "Company": ("#6a4ce2", "star"),
    "Broker": ("#008a17", "triangleDown"),
    "Expert": ("#ec4647", "dot"),
    "Application": ("#00b894", "triangle"),
}
UNKNOWN_STYLE = ("#9c9c9c", "dot")
# legend glyph of each vis-network shape
GLYPH = {
    "dot": "●",
    "diamond": "◆",
    "square": "■",
    "triangle": "▲",
    "triangleDown": "▼",
    "hexagon": "⬢",
    "star": "★",
}
# property drawn under the node, when it is not the key
CAPTION_PROP = {
    "Address": "label",
    "Building": "label",
    "Company": "name",
    "Broker": "broker_name",
    "Expert": "label",
}
EDGE_COLOR = "#9c9c9c"
TEXT_COLOR = "#191919"

Vertex = dict[str, Any]
Edge = dict[str, Any]


@dataclass(frozen=True)
class Neighbourhood:
    start: Vertex
    vertices: dict[int, Vertex]
    edges: dict[int, Edge]
    hops: int  # hops actually drawn
    skipped: tuple[int, int] | None = None  # (hop left out, nodes it would have reached)


# Given the graph ids of a frontier, return every (edge, other end) touching them.
Step = Callable[[list[int]], Iterable[tuple[Edge, Vertex]]]


# ------------------------------------------------------------------ query
def start_query(label: str) -> str:
    spec = node(label)
    lab, key = check_identifier(spec.label, "label"), check_identifier(spec.key, "key")
    return f"MATCH (s:{lab}) WHERE s.{key} = $id RETURN s"


def db_step(conn) -> Step:
    def step(ids: list[int]) -> list[tuple[Edge, Vertex]]:
        return [
            (e, b)
            for q in HOP_QUERIES
            for e, b in cypher(conn, q, {"ids": ids}, columns=("e", "b"))
        ]

    return step


def fetch(conn, label: str, key: str, hops: int) -> Neighbourhood | None:
    """The neighbourhood of the `label` node whose key is `key`, or None if there is none."""
    found = cypher(conn, start_query(label), {"id": key}, columns=("s",))
    if not found:
        return None
    return expand(found[0][0], hops, db_step(conn))


# ------------------------------------------------------------------ pure walk
def expand(start: Vertex, hops: int, step: Step, max_nodes: int = MAX_NODES) -> Neighbourhood:
    """Breadth-first walk from `start`, `hops` edges deep.

    Hop h follows every edge of the nodes first reached at hop h-1, in both directions:
    the result is every node within `hops` edges, and every edge on a path of at most `hops`
    edges from the start (the same set as an undirected [*1..hops] pattern). Edge direction
    is kept as stored (start_id -> end_id).

    A hop is drawn whole or not at all: if hop h (h > 1) would bring more than `max_nodes`
    nodes, the walk stops at h-1 and says so (`skipped`), rather than drawing an arbitrary
    part of it.
    """
    if hops not in HOPS:
        raise ValueError(f"hops must be in {HOPS.start}..{HOPS.stop - 1}, got {hops!r}")
    vertices: dict[int, Vertex] = {start["id"]: start}
    edges: dict[int, Edge] = {}
    frontier = [start["id"]]
    for hop in range(1, hops + 1):
        if not frontier:
            break
        new_vertices: dict[int, Vertex] = {}
        new_edges: dict[int, Edge] = {}
        for e, b in step(frontier):
            new_edges.setdefault(e["id"], e)
            if b["id"] not in vertices:
                new_vertices.setdefault(b["id"], b)
        reached = len(vertices) + len(new_vertices)
        if hop > 1 and reached > max_nodes:
            return Neighbourhood(start, vertices, edges, hop - 1, (hop, reached))
        vertices.update(new_vertices)
        edges.update(new_edges)
        frontier = list(new_vertices)
    return Neighbourhood(start, vertices, edges, hops)


def _fmt(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(_fmt(v) for v in value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def tooltip(element: Vertex | Edge) -> str:
    """Plain text, one `property: value` per line, the node key first."""
    props = dict(element.get("properties") or {})
    first: list[str] = []
    key = KEYS.get(element.get("label"))  # None for an edge
    if key in props:
        first = [f"{key}: {_fmt(props.pop(key))}"]
    lines = [element["label"], *first, *(f"{k}: {_fmt(v)}" for k, v in sorted(props.items()))]
    return "\n".join(lines)


def caption(vertex: Vertex) -> str:
    """Short text drawn under the node."""
    p = vertex.get("properties") or {}
    label = vertex.get("label")
    if label == "Person":
        text = f"{p.get('first_name', '')} {p.get('last_name', '')}".strip()
    elif label == "Vehicle":
        plates = p.get("plates") or []
        text = plates[0] if plates else f"{p.get('make', '')} {p.get('model', '')}".strip()
    else:
        text = str(p.get(CAPTION_PROP.get(label) or KEYS.get(label), ""))
    text = text or str(vertex["id"])
    return text if len(text) <= 32 else text[:31] + "…"


def build_network(start: Vertex, vertices: dict[int, Vertex], edges: dict[int, Edge]) -> Network:
    net = Network(
        height="88vh", width="100%", directed=True, cdn_resources="in_line", font_color=TEXT_COLOR
    )
    # spread the nodes so captions and edge labels do not collide (default is too tight)
    net.repulsion(node_distance=220, spring_length=180, central_gravity=0.15)
    for vid, v in vertices.items():
        color, shape = STYLE.get(v["label"], UNKNOWN_STYLE)
        is_start = vid == start["id"]
        net.add_node(
            vid,
            label=caption(v),
            title=tooltip(v),
            color={"background": color, "border": TEXT_COLOR if is_start else color},
            shape=shape,
            size=28 if is_start else 14,
            borderWidth=4 if is_start else 1,
        )
    for e in edges.values():
        net.add_edge(
            e["start_id"],
            e["end_id"],
            label=e["label"],
            title=tooltip(e),
            color=EDGE_COLOR,
            width=2,
            font={"size": 9, "color": "#6b6b6b", "strokeWidth": 0, "align": "middle"},
        )
    return net


# ------------------------------------------------------------------ page
_CSS = """
<style>
  body { margin: 0; font-family: system-ui, sans-serif; color: #191919; }
  #mynetwork { box-sizing: border-box; }
  .viz-head { padding: 8px 16px; border-bottom: 1px solid #e3e3e3; }
  .viz-head h1 { font-size: 16px; margin: 0 0 4px; }
  .viz-head .meta { font-size: 13px; color: #6b6b6b; }
  .viz-head .warn { font-size: 13px; color: #191919; font-weight: 600; }
  .viz-legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: 13px; margin-top: 4px; }
  .viz-legend span { display: inline-flex; align-items: center; gap: 6px; }
  .viz-legend b { font-size: 15px; line-height: 1; }
  div.vis-tooltip { white-space: pre-line; font-family: ui-monospace, monospace;
                    font-size: 12px; max-width: 480px; }
  .viz-table { clear: both; padding: 8px 16px 24px; font-size: 13px; }
  .viz-table summary { cursor: pointer; font-weight: 600; }
  .viz-table table { border-collapse: collapse; margin-top: 8px; }
  .viz-table th, .viz-table td { text-align: left; padding: 3px 12px 3px 0;
                                 border-bottom: 1px solid #e3e3e3; }
  .viz-table td.key { font-family: ui-monospace, monospace; user-select: all; }
</style>
"""


def skipped_message(nb: Neighbourhood) -> str:
    if nb.skipped is None:
        return ""
    hop, reached = nb.skipped
    return (
        f"Hop {hop} not drawn: it would bring the view to {reached} nodes (limit {MAX_NODES}). "
        f"Showing {nb.hops} hop(s); start from a less connected node to see further."
    )


def header_html(nb: Neighbourhood, hops: int) -> str:
    """Title (start node, hops asked), counts, legend, and the warning when a hop was left out."""
    start = nb.start
    key = (start.get("properties") or {}).get(KEYS.get(start["label"]), start["id"])
    counts: dict[str, int] = {}
    for v in nb.vertices.values():
        counts[v["label"]] = counts.get(v["label"], 0) + 1
    legend = []
    for label in [n.label for n in NODES if n.label in counts] + sorted(
        set(counts) - {n.label for n in NODES}
    ):
        color, shape = STYLE.get(label, UNKNOWN_STYLE)
        legend.append(
            f'<span><b style="color:{color}">{GLYPH.get(shape, "●")}</b>'
            f"{html.escape(label)} ({counts[label]})</span>"
        )
    warn = f'<div class="warn">⚠ {skipped_message(nb)}</div>' if nb.skipped else ""
    return (
        '<div class="viz-head">'
        f"<h1>{html.escape(start['label'])} {html.escape(str(key))} : {hops} hop(s)</h1>"
        f'<div class="meta">{len(nb.vertices)} nodes, {len(nb.edges)} edges. Hover a node or an '
        "edge for its properties; drag to rearrange; scroll to zoom. Thick border = start "
        "node. Keys to copy: table below the graph.</div>"
        f'<div class="viz-legend">{"".join(legend)}</div>{warn}</div>'
    )


def table_html(start: Vertex, vertices: dict[int, Vertex]) -> str:
    """Every drawn node as a table row: the readable view, and the place to copy a key
    (a hover tooltip vanishes when the pointer leaves the node)."""
    order = {n.label: i for i, n in enumerate(NODES)}

    def sort_key(v: Vertex) -> tuple:
        return (v["id"] != start["id"], order.get(v["label"], len(order)), v["label"], caption(v))

    rows = []
    for v in sorted(vertices.values(), key=sort_key):
        key = (v.get("properties") or {}).get(KEYS.get(v["label"]), "")
        rows.append(
            f"<tr><td>{html.escape(v['label'])}</td>"
            f'<td class="key">{html.escape(str(key))}</td>'
            f"<td>{html.escape(caption(v))}</td></tr>"
        )
    return (
        f'<details class="viz-table"><summary>Nodes ({len(vertices)}): labels and keys'
        "</summary><table><thead><tr><th>Label</th><th>Key (click to select)</th>"
        f"<th>Caption</th></tr></thead><tbody>{''.join(rows)}</tbody></table></details>"
    )


# pyvis boilerplate removed so the page works offline: Bootstrap from a CDN (only styles the
# card around the canvas) and its empty <h1> heading (we draw our own header).
_PYVIS_EXTRAS = re.compile(
    r"<link[^>]*bootstrap[^>]*/>|<script[^>]*bootstrap[^>]*>\s*</script>"
    r"|<center>\s*<h1>\s*</h1>\s*</center>",
    re.DOTALL,
)


def render_html(net: Network, header: str, footer: str = "") -> str:
    """Standalone page: vis-network inlined, no network access needed."""
    page = _PYVIS_EXTRAS.sub("", net.generate_html())
    page = page.replace("</head>", _CSS + "</head>", 1)
    page = page.replace("</body>", footer + "</body>", 1)
    return re.sub(r"<body([^>]*)>", lambda m: f"<body{m.group(1)}>{header}", page, count=1)


def output_path(label: str, key: str, hops: int) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", key)[:64]
    return OUT_DIR / f"{label.lower()}_{safe}_{hops}h.html"


# ------------------------------------------------------------------ CLI
def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m graph.viz",
        description="Draw the neighbourhood of one node of the fraud graph (HTML, pyvis).",
    )
    start = parser.add_mutually_exclusive_group(required=True)
    for spec in NODES:
        start.add_argument(
            f"--{spec.label.lower()}",
            metavar=spec.key.upper(),
            dest=f"start_{spec.label}",
            help=f"start from the {spec.label} with this {spec.key}",
        )
    parser.add_argument(
        "--hops", type=int, choices=list(HOPS), default=2, help="path length (default 2)"
    )
    parser.add_argument("--out", type=Path, help="output file (default reports/viz/...)")
    parser.add_argument("--open", action="store_true", help="open the page in the browser")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    label, key = next(
        (spec.label, getattr(args, f"start_{spec.label}"))
        for spec in NODES
        if getattr(args, f"start_{spec.label}") is not None
    )
    with age_session() as conn:
        nb = fetch(conn, label, key, args.hops)
    if nb is None:
        print(f"No {label} with {node(label).key} = {key!r} in the graph.", file=sys.stderr)
        return 1

    net = build_network(nb.start, nb.vertices, nb.edges)
    page = render_html(net, header_html(nb, args.hops), table_html(nb.start, nb.vertices))
    out = args.out or output_path(label, key, args.hops)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")  # not pyvis write_html: platform encoding on Windows

    print(f"{label} {key}: {len(nb.vertices)} nodes, {len(nb.edges)} edges, {nb.hops} hop(s)")
    if nb.skipped:
        print(f"WARNING: {skipped_message(nb)}")
    print(f"Written: {out.resolve()}")
    if args.open:
        webbrowser.open(out.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
