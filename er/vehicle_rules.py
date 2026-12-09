"""Vehicle matching rules: the worked example of a rules module (written by Claude).

Read it before writing er/person_rules.py: same contract (one pair in, one Decision out,
reasons for every decision), simpler domain.

What we know about the data (docs/data_generation.md):
* the VIN identifies the car, but 1-3 % are mistyped and third-party VINs are often missing;
* the Belgian plate follows the OWNER: a car sold gets a new plate, and an owner's new car
  inherits the old plate. Same plate != same car;
* make / model are reliable when present (CRM applications have neither);
* context helps: a CRM application accepted as policy P declares P's car. Two mentions of
  the same plate attached to the same policy are the same car.
"""

from __future__ import annotations

from rapidfuzz.distance import Levenshtein

from er.model import Decision, VehicleMention


def score_pair(a: VehicleMention, b: VehicleMention) -> Decision:
    makes_conflict = bool(a.make and b.make and a.make != b.make)
    models_conflict = bool(a.model and b.model and a.model != b.model)

    if a.vin and b.vin:
        if a.vin == b.vin:
            return Decision(1.0, "match", ("VIN_EXACT",))
        # one typo in a 17-character identifier, on a car of the same make
        if Levenshtein.distance(a.vin, b.vin) == 1 and not makes_conflict:
            return Decision(0.9, "match", ("VIN_ONE_TYPO", "MAKE_COMPATIBLE"))
        # two different VINs are two different cars, whatever the plate says
        return Decision(0.0, "non_match", ("VIN_DIFFERENT",))

    # at least one VIN missing: only the plate is left, and it follows the owner
    if a.plate and a.plate == b.plate:
        if makes_conflict or models_conflict:
            # the owner's next car inherited the plate
            return Decision(0.1, "non_match", ("PLATE_EXACT", "MAKE_OR_MODEL_DIFFERENT"))
        if a.policy_hks & b.policy_hks:
            # same plate on the same policy: the policy insures one car
            return Decision(0.95, "match", ("PLATE_EXACT", "SAME_POLICY", "VIN_MISSING"))
        if a.make and b.make and a.model and b.model:
            return Decision(0.8, "match", ("PLATE_EXACT", "MAKE_MODEL_EXACT", "VIN_MISSING"))
        # same plate, nothing to confirm it is the same car: an analyst decides
        return Decision(0.5, "review", ("PLATE_EXACT", "VIN_MISSING", "MAKE_MODEL_UNKNOWN"))

    return Decision(0.0, "non_match", ("NO_SHARED_IDENTIFIER",))
