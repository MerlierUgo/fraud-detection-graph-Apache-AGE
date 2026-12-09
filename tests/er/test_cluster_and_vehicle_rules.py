"""Clustering guard against chaining, and the vehicle rules (worked example)."""

from __future__ import annotations

from er.cluster import Edge, cluster
from er.model import VehicleMention
from er.vehicle_rules import score_pair


def test_matches_are_merged_transitively():
    entity, _ = cluster("abc", [Edge("a", "b", 0.9, "match"), Edge("b", "c", 0.8, "match")])
    assert entity["a"] == entity["b"] == entity["c"]


def test_chaining_is_refused_when_two_members_were_judged_different():
    """a~b and b~c, but a and c are different people: the weaker merge (b-c) is refused."""
    entity, _ = cluster(
        "abc",
        [
            Edge("a", "b", 0.95, "match"),
            Edge("b", "c", 0.70, "match"),
            Edge("a", "c", 0.05, "non_match"),
        ],
    )
    assert entity["a"] == entity["b"] != entity["c"]


def test_review_does_not_merge_and_ids_are_deterministic():
    edges = [Edge("x", "y", 0.5, "review")]
    e1, _ = cluster(["y", "x"], edges)
    e2, _ = cluster(["x", "y"], edges)
    assert e1["x"] != e1["y"] and e1 == e2


V = VehicleMention("v1", "PA", "1ABC123", "WVWZZZ1KZAW000001", "VOLKSWAGEN", "GOLF")


def test_same_vin_matches_and_one_typo_too():
    assert score_pair(V, V).decision == "match"
    typo = VehicleMention("v2", "CL", None, "WVWZZZ1KZAW000007", "VOLKSWAGEN", None)
    assert score_pair(V, typo).decision == "match"


def test_same_plate_different_model_is_the_owners_next_car():
    next_car = VehicleMention("v3", "CL", "1ABC123", None, "VOLKSWAGEN", "POLO")
    assert score_pair(V, next_car).decision == "non_match"


def test_same_plate_same_policy_matches_without_vin():
    pa = VehicleMention("v4", "PA", "1ABC123", None, "VOLKSWAGEN", "GOLF", frozenset({"p1"}))
    crm = VehicleMention("v5", "CRM", "1ABC123", None, None, None, frozenset({"p1"}))
    assert score_pair(pa, crm).decision == "match"
