"""Registry of injected fraud patterns (ground truth: truth.injected_patterns).

Each pattern builds entities and claims through the Factory, then records itself with
`f.record("fraud", ...)`. The claim budget (n_claims * fraud_rate) is shared evenly
between patterns; every pattern gets at least one instance.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from data_gen.factory import Factory
from data_gen.patterns import (
    companies,
    graph_wide,
    network_position,
    repeated_entities,
    timing_roles,
)


@dataclass(frozen=True)
class PatternSpec:
    pattern_type: str
    family: str
    inject: Callable[[Factory], object]
    avg_claims: float  # used to turn the claim budget into a number of instances


PATTERNS: list[PatternSpec] = [
    PatternSpec("ADDR_SHARED", "repeated_entities", repeated_entities.shared_address, 3.5),
    PatternSpec(
        "VEHICLE_MULTI_CLAIM", "repeated_entities", repeated_entities.vehicle_multi_claim, 3.5
    ),
    PatternSpec("RECURRING_GROUP", "repeated_entities", repeated_entities.recurring_group, 4.0),
    PatternSpec("QUICK_CLAIM", "timing_roles", timing_roles.quick_claim, 1.3),
    PatternSpec("REAPPLY_AFTER_REFUSAL", "timing_roles", timing_roles.reapply_after_refusal, 1.5),
    PatternSpec("ROLE_SWAP", "timing_roles", timing_roles.role_swap, 2.3),
    PatternSpec(
        "INTERMEDIARY_CLUSTER", "network_position", network_position.intermediary_cluster, 11.2
    ),
    PatternSpec("RSR_PROXIMITY", "network_position", network_position.rsr_proximity, 2.5),
    PatternSpec(
        "DIRECTOR_OVERLAP",
        "company_structure",
        partial(companies.company_network, circular=False),
        5.0,
    ),
    PatternSpec(
        "CIRCULAR_OWNERSHIP",
        "company_structure",
        partial(companies.company_network, circular=True),
        5.0,
    ),
    PatternSpec(
        "DISTRESSED_COMPANY",
        "company_risk",
        partial(companies.company_at_center, distressed=True),
        4.5,
    ),
    PatternSpec(
        "MICRO_COMPANY", "company_risk", partial(companies.company_at_center, distressed=False), 4.5
    ),
]
PATTERN_TYPES = [p.pattern_type for p in PATTERNS] + ["BRIDGE_PERSON"]


def inject_all(f: Factory, budget: int) -> int:
    """Inject every pattern, then bridges. Returns the number of fraudulent claims created."""
    per_pattern = budget / len(PATTERNS)
    for spec in PATTERNS:
        for _ in range(max(1, round(per_pattern / spec.avg_claims))):
            spec.inject(f)
    n_networks = sum(1 for r in f.world.truth if r.pattern_type in graph_wide.BRIDGEABLE)
    for _ in range(max(1, n_networks // 6)):
        graph_wide.bridge_person(f)
    return sum(1 for c in f.world.claims.values() if c.is_fraud)
