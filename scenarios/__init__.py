"""Fraud scenarios SC01..SC19b (phase 5): the USER's part (CLAUDE.md, learning mode).

Claude delivers stubs only: one module per scenario (`scNN_<name>.py`) with its docstring,
the expected output (`scenarios.base.Hit`) and a failing test in tests/scenarios/. The
implementation is written by the user, with progressive hints on request.

Rules a scenario follows:
* it reads the graph (`core.db.cypher()`, values as $params) and, when needed, the vault or
  `er` with the PIPELINE role; never `truth`, never `data_gen`, never `backtest`;
* it computes derived relations itself ("common director", counts, ratios): the graph does
  not store them (docs/graph_model.md, G15);
* `as_of` bounds what it may see: a fact dated after `as_of` must not influence the result
  (no leakage in the back-test).
"""
