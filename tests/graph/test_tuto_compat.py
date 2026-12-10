"""The user's Cypher tutorial (sql/test/tuto_cypher_age.sql) must keep working.

AGE never errors on a renamed property, label or role value: the query just returns no
row, or nulls. So these tests replay the anchored tutorial queries (steps 2, 3, 4, 5 and 7,
not the sandbox graph of step 10) and require NON-EMPTY results with the properties set.
Values are passed as $params (project rule); the tutorial writes them inline.

The tutorial also depends on two data anchors of the dev dataset: claim CL-2023-000012
(with several parties who have an address) and persons named VOS. A generator change
shifts the deterministic data: if an anchor disappears, the generator must reserve it.
"""

from __future__ import annotations

import pytest

from core.db import cypher

pytestmark = pytest.mark.db

CLAIM = {"claim": "CL-2023-000012"}


def test_2a_persons_named_vos(conn):
    rows = cypher(
        conn,
        "MATCH (p:Person) WHERE p.last_name = $name RETURN p.first_name, p.last_name",
        {"name": "VOS"},
        columns=("first_name", "last_name"),
    )
    assert rows
    assert all(last == "VOS" for _, last in rows)


def test_2b_claims_have_type_and_amount(conn):
    rows = cypher(
        conn,
        "MATCH (c:Claim) RETURN c.claim_number, c.incident_type, c.amount_claimed "
        "ORDER BY c.amount_claimed DESC LIMIT 10",
        columns=("claim", "incident", "amount"),
    )
    assert len(rows) == 10
    assert all(claim and incident and amount is not None for claim, incident, amount in rows)


def test_3a_anchor_claim_has_several_parties(conn):
    rows = cypher(
        conn,
        "MATCH (p:Person)-[r:INVOLVED_IN]->(c:Claim) WHERE c.claim_number = $claim "
        "RETURN p.first_name, p.last_name, r.role",
        CLAIM,
        columns=("first_name", "last_name", "role"),
    )
    assert len(rows) >= 2
    assert all(last and role for _, last, role in rows)


def test_3b_roles_include_third_party(conn):
    rows = cypher(
        conn,
        "MATCH ()-[r:INVOLVED_IN]->() RETURN r.role, count(*) AS total",
        columns=("role", "total"),
    )
    roles = {role for role, _ in rows}
    assert "third_party" in roles  # used by Ex 3.1 and the role-swap solution


def test_3c_direction_matters(conn):
    rows = cypher(conn, "MATCH (c:Claim)-[:INVOLVED_IN]->(p:Person) RETURN count(*)")
    assert rows == [(0,)]


def test_4a_anchor_claim_policy_and_holder(conn):
    rows = cypher(
        conn,
        "MATCH (c:Claim)-[:ON_POLICY]->(pol:Policy)<-[:HOLDS]-(h:Person) "
        "WHERE c.claim_number = $claim "
        "RETURN c.incident_type, c.amount_claimed, pol.policy_number, pol.product, h.last_name",
        CLAIM,
        columns=("incident", "amount", "policy", "product", "holder"),
    )
    assert len(rows) == 1
    assert all(value is not None for value in rows[0])


def test_4b_anchor_claim_parties_have_addresses(conn):
    rows = cypher(
        conn,
        "MATCH (p:Person)-[r:INVOLVED_IN]->(c:Claim), (p)-[l:LIVES_AT]->(a:Address) "
        "WHERE c.claim_number = $claim "
        "RETURN p.last_name, r.role, a.label, l.since, l.until",
        CLAIM,
        columns=("last_name", "role", "address", "since", "until"),
    )
    assert rows
    assert all(address and since for _, _, address, since, _ in rows)


def test_4c_holders_involved_in_their_own_claim(conn):
    rows = cypher(
        conn,
        "MATCH (h:Person)-[:HOLDS]->(pol:Policy)<-[:ON_POLICY]-(c:Claim), "
        "(h)-[r:INVOLVED_IN]->(c) RETURN c.claim_number, h.last_name, r.role LIMIT 10",
        columns=("claim", "holder", "role"),
    )
    assert len(rows) == 10


def test_5b_current_addresses_have_null_until(conn):
    rows = cypher(
        conn,
        "MATCH (p:Person)-[l:LIVES_AT]->(a:Address) "
        "WHERE l.until IS NULL OR l.until = '' "
        "WITH a, count(DISTINCT p) AS nb WHERE nb > 3 RETURN a.label, nb",
        columns=("address", "nb"),
    )
    assert rows


def test_7a_pairs_sharing_two_claims(conn):
    rows = cypher(
        conn,
        "MATCH (p1:Person)-[:INVOLVED_IN]->(c:Claim)<-[:INVOLVED_IN]-(p2:Person) "
        "WHERE id(p1) < id(p2) "
        "WITH p1, p2, count(c) AS nb WHERE nb >= 2 RETURN p1.last_name, p2.last_name, nb LIMIT 20",
        columns=("p1", "p2", "nb"),
    )
    assert rows
