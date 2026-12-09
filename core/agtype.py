"""Parse Apache AGE `agtype` text output into plain Python objects.

psycopg returns agtype columns as text, e.g.::

    {"id": 844424930131969, "label": "Person", "properties": {...}}::vertex
    [{...}::vertex, {...}::edge, {...}::vertex]::path
    1.5::numeric
    "p1"

It is JSON, except for the `::vertex`, `::edge`, `::path`, `::numeric` type
annotations that follow a value. We strip those annotations, but only outside of
JSON strings (a property value may legitimately contain "::vertex").
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

_ANNOTATIONS = ("vertex", "edge", "path", "numeric")


def _strip_annotations(text: str) -> tuple[str, bool]:
    """Remove type annotations outside strings. Returns (json_text, had_numeric)."""
    out: list[str] = []
    i, n = 0, len(text)
    in_string = False
    had_numeric = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if text.startswith("::", i):
            for ann in _ANNOTATIONS:
                if text.startswith(ann, i + 2):
                    had_numeric = had_numeric or ann == "numeric"
                    i += 2 + len(ann)
                    break
            else:
                raise ValueError(f"Unknown agtype annotation at {i}: {text[i : i + 20]!r}")
            continue
        out.append(ch)
        i += 1
    return "".join(out), had_numeric


def parse_agtype(value: str | None) -> Any:
    """Convert one agtype text value to Python (dict / list / str / int / float / Decimal / None).

    Vertices become ``{"id", "label", "properties"}`` dicts, edges also carry
    ``start_id`` / ``end_id``, paths become a list alternating vertex / edge dicts.
    If the value contains a ``::numeric``, its decimals are parsed as
    :class:`decimal.Decimal` (exact); integers stay ``int``.
    """
    if value is None:
        return None
    cleaned, had_numeric = _strip_annotations(value)
    if had_numeric:
        return json.loads(cleaned, parse_float=Decimal)
    return json.loads(cleaned)
