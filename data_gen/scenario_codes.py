"""Scenario codes (SC01..SC19b) and the mapping from generator patterns to them.

Every truth record carries the code of the scenario it illustrates: an injected fraud
pattern is a true positive of that scenario, a legit trap is a look-alike it must NOT flag.
The mapping lives here only; an unmapped pattern type is a generator bug (KeyError).
Scenario titles follow the v2 spec (PROMPT_POC_v2_scenarios.md, section 4).
"""

from __future__ import annotations

SCENARIOS: dict[str, str] = {
    "SC01": "Micro company with too many claims",
    "SC02": "Parties co-occurring on several claims",
    "SC03": "Address shared by unrelated claims",
    "SC04": "Same party with claims on several policies and LoBs",
    "SC05": "Quick claims after inception, in a group",
    "SC06": "Guilt by association",
    "SC07": "Risk shifting between related companies",
    "SC08": "New application after cancellation or refusal",
    "SC09": "Misrepresentation at underwriting",
    "SC10": "Ownership chain between claiming companies",
    "SC11": "Circular ownership",
    "SC12": "Cluster with low Multiscore",
    "SC13": "Bridge entity between two claim groups",
    "SC14": "Common directors",
    "SC15": "Claim of an entity in difficulty",
    "SC16": "Cluster around a broker",
    "SC17": "Same insured object on several policies",
    "SC18": "Same vehicle on several claims (motor)",
    "SC19": "Claimant / third-party role swap (motor)",
    "SC19b": "Driver linked to many different policyholders",
}

# kind "fraud": pattern_type -> scenario code
FRAUD_SCENARIO: dict[str, str] = {
    "MICRO_COMPANY": "SC01",
    "RECURRING_GROUP": "SC02",
    "ADDR_SHARED": "SC03",
    "QUICK_CLAIM": "SC05",
    "RSR_PROXIMITY": "SC06",
    "REAPPLY_AFTER_REFUSAL": "SC08",
    "CIRCULAR_OWNERSHIP": "SC11",
    "BRIDGE_PERSON": "SC13",
    "DIRECTOR_OVERLAP": "SC14",
    "DISTRESSED_COMPANY": "SC15",
    "INTERMEDIARY_CLUSTER": "SC16",
    "VEHICLE_MULTI_CLAIM": "SC18",
    "ROLE_SWAP": "SC19",
}

# kind "trap": pattern_type -> scenario code it looks like
TRAP_SCENARIO: dict[str, str] = {
    "LARGE_GARAGE": "SC02",
    "APARTMENT_BUILDING": "SC03",
    "COLOCATION": "SC03",
    "LARGE_HOUSEHOLD": "SC03",
    "EARLY_CLAIM_HONEST": "SC05",
    "RSR_NO_ACTIVITY": "SC06",
    "HOLDING_GROUP": "SC11",
    "DISTRESSED_NO_CLAIMS": "SC15",
    "LARGE_BROKER": "SC16",
    "LEASING_FLEET": "SC18",
}

KINDS = ("fraud", "trap")


def scenario_of(kind: str, pattern_type: str) -> str:
    """Scenario code of a truth record. Raises KeyError for an unknown kind or pattern."""
    table = {"fraud": FRAUD_SCENARIO, "trap": TRAP_SCENARIO}[kind]
    return table[pattern_type]
