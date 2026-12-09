"""Family 'graph-wide': a bridge person connecting otherwise separate fraud networks.

The other graph-wide signal (application inconsistent with the graph history) is carried
by REAPPLY_AFTER_REFUSAL: the new application declares 0 prior claims while the person's
history is in the graph under their real identity.
"""

from __future__ import annotations

from data_gen.factory import Factory
from data_gen.model import ClaimParty, TruthRecord


def bridge_person(f: Factory) -> TruthRecord | None:
    """One person appears (witness / passenger) in claims of two different fraud networks.
    Picked late: needs at least two network-type fraud records to bridge."""
    networks = [
        r
        for r in f.world.truth
        if r.kind == "fraud" and r.pattern_type in BRIDGEABLE and len(r.claim_ids) >= 2
    ]
    if len(networks) < 2:
        return None
    a, b = f.rng.sample(networks, k=2)
    bridge = f.loner()
    by_number = {c.claim_number: c for c in f.world.claims.values()}
    touched = []
    for rec in (a, b):
        claim = by_number[f.rng.choice(rec.claim_ids)]
        claim.parties.append(ClaimParty(bridge.person_id, f.rng.choice(["witness", "passenger"])))
        touched.append(claim.claim_number)
    return f.record(
        "fraud",
        "BRIDGE_PERSON",
        "graph_wide",
        f"person bridging {a.record_id} ({a.pattern_type}) and {b.record_id} ({b.pattern_type})",
        {"person": [bridge.person_id]},
        touched,
    )


BRIDGEABLE = (
    "ADDR_SHARED",
    "RECURRING_GROUP",
    "INTERMEDIARY_CLUSTER",
    "DIRECTOR_OVERLAP",
    "CIRCULAR_OWNERSHIP",
)
