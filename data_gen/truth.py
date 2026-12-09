"""Ground truth tables (schema `truth`). Read by the back-test and ER evaluation ONLY."""

from __future__ import annotations

import json
from collections import defaultdict

import pandas as pd

from data_gen.model import World

COLUMNS: dict[str, list[str]] = {
    "truth.injected_patterns": [
        "pattern_id",
        "pattern_type",
        "family",
        "description",
        "entity_ids",
        "claim_numbers",
    ],
    "truth.benign_patterns": [
        "benign_id",
        "benign_type",
        "family",
        "description",
        "entity_ids",
        "claim_numbers",
    ],
    "truth.claim_label": ["claim_number", "golden_claim_id", "is_fraud", "pattern_ids"],
    "truth.golden_person": [
        "person_id",
        "first_name",
        "last_name",
        "birth_date",
        "gender",
        "language",
        "household_id",
    ],
    "truth.golden_address": [
        "address_id",
        "street_fr",
        "street_nl",
        "house_number",
        "box",
        "postcode",
        "locality_fr",
        "locality_nl",
        "building_id",
    ],
    "truth.golden_vehicle": [
        "vehicle_id",
        "vin",
        "make",
        "model",
        "model_year",
        "owner_company_id",
    ],
    "truth.golden_company": ["company_id", "bce", "name", "kind", "status"],
}


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def truth_frames(w: World) -> dict[str, pd.DataFrame]:
    rows: dict[str, list[dict]] = defaultdict(list)
    patterns_of_claim: dict[str, list[str]] = defaultdict(list)
    for r in w.truth:
        if r.kind == "fraud":
            rows["truth.injected_patterns"].append(
                {
                    "pattern_id": r.record_id,
                    "pattern_type": r.pattern_type,
                    "family": r.family,
                    "description": r.description,
                    "entity_ids": _json(r.entity_ids),
                    "claim_numbers": _json(r.claim_ids),
                }
            )
            for n in r.claim_ids:
                patterns_of_claim[n].append(r.record_id)
        else:
            rows["truth.benign_patterns"].append(
                {
                    "benign_id": r.record_id,
                    "benign_type": r.pattern_type,
                    "family": r.family,
                    "description": r.description,
                    "entity_ids": _json(r.entity_ids),
                    "claim_numbers": _json(r.claim_ids),
                }
            )

    for c in sorted(w.claims.values(), key=lambda c: c.claim_number):
        rows["truth.claim_label"].append(
            {
                "claim_number": c.claim_number,
                "golden_claim_id": c.claim_id,
                "is_fraud": c.is_fraud,
                "pattern_ids": _json(patterns_of_claim.get(c.claim_number, [])),
            }
        )
    for p in w.persons.values():
        rows["truth.golden_person"].append(
            {
                "person_id": p.person_id,
                "first_name": p.first_name,
                "last_name": p.last_name,
                "birth_date": p.birth_date,
                "gender": p.gender,
                "language": p.language,
                "household_id": p.household_id,
            }
        )
    for a in w.addresses.values():
        rows["truth.golden_address"].append(
            {
                "address_id": a.address_id,
                "street_fr": a.street_fr,
                "street_nl": a.street_nl,
                "house_number": a.house_number,
                "box": a.box,
                "postcode": a.locality.postcode,
                "locality_fr": a.locality.locality_fr,
                "locality_nl": a.locality.locality_nl,
                "building_id": a.building_id,
            }
        )
    for v in w.vehicles.values():
        rows["truth.golden_vehicle"].append(
            {
                "vehicle_id": v.vehicle_id,
                "vin": v.vin,
                "make": v.make,
                "model": v.model,
                "model_year": v.year,
                "owner_company_id": v.owner_company_id,
            }
        )
    for c in w.companies.values():
        rows["truth.golden_company"].append(
            {
                "company_id": c.company_id,
                "bce": c.bce,
                "name": c.name,
                "kind": c.kind,
                "status": c.status,
            }
        )
    return {t: pd.DataFrame(rows[t], columns=cols) for t, cols in COLUMNS.items()}
