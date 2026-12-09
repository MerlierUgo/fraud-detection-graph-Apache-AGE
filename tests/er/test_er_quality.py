"""YOUR quality gate: precision / recall of person resolution against the ground truth.

Back-test with the admin role (the only one allowed to read `truth`). Full report:
`make er-eval` (reports/er_eval.md), with examples of missed links and false merges.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.db, pytest.mark.learning]


def test_persons_are_rarely_merged_wrongly(er_report):
    """A false merge invents a link between strangers: in a fraud graph, a fake network."""
    assert er_report.scores["person"].precision >= 0.98


def test_most_identities_are_reunited(er_report):
    assert er_report.scores["person"].recall >= 0.92


def test_fraudsters_identities_are_reunited(er_report):
    """The persons of the injected fraud patterns: what phase 5 scenarios depend on.
    Some of them alter their identity on purpose: 80 % required, 90 % is the bonus goal."""
    assert er_report.scores["person (fraud patterns)"].recall >= 0.80
