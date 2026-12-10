"""Every truth record is tied to a v2 scenario code (SC01..SC19b)."""

from data_gen.patterns import PATTERN_TYPES
from data_gen.scenario_codes import FRAUD_SCENARIO, SCENARIOS, TRAP_SCENARIO
from data_gen.truth import truth_frames


def test_mappings_use_known_codes():
    assert set(FRAUD_SCENARIO.values()) <= SCENARIOS.keys()
    assert set(TRAP_SCENARIO.values()) <= SCENARIOS.keys()


def test_every_injected_pattern_type_is_mapped():
    assert set(PATTERN_TYPES) == FRAUD_SCENARIO.keys()


def test_every_record_has_its_scenario(world):
    for r in world.truth:
        table = FRAUD_SCENARIO if r.kind == "fraud" else TRAP_SCENARIO
        assert r.kind in ("fraud", "trap")
        assert r.scenario_code == table[r.pattern_type]
        assert r.record_id.startswith("FRD" if r.kind == "fraud" else "TRP")


def test_truth_tables_split_by_kind(world):
    t = truth_frames(world)
    inj, traps = t["truth.injected_patterns"], t["truth.legit_traps"]
    assert len(inj) == sum(r.kind == "fraud" for r in world.truth)
    assert len(traps) == sum(r.kind == "trap" for r in world.truth)
    assert inj.pattern_id.str.startswith("FRD").all()
    assert traps.pattern_id.str.startswith("TRP").all()
