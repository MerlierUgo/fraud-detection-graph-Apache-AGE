"""External mocks: Graydon (companies, directors, shareholders), RSR (Datassur), FRISS daily scores.

Formats are invented but plausible. They are *external*: their identifiers (BCE, names)
never match our internal keys directly — linking them is part of entity resolution.
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import date

import pandas as pd

from data_gen import noise, refdata
from data_gen.ids import format_bce
from data_gen.model import World
from data_gen.sources import Projector

GRAYDON, RSR, FRISS, URBIS = "GRAYDON", "RSR_DATASSUR", "FRISS", "URBIS"

COLUMNS: dict[str, list[str]] = {
    "ext.graydon_company": [
        "extract_date",
        "record_source",
        "bce",
        "company_name",
        "legal_form",
        "nace_code",
        "nace_label",
        "founding_date",
        "employees",
        "equity_eur",
        "payment_score",
        "status",
        "street",
        "house_number",
        "box",
        "postcode",
        "city",
    ],
    "ext.graydon_director": [
        "extract_date",
        "record_source",
        "director_record_id",
        "bce",
        "first_name",
        "last_name",
        "birth_date",
        "role",
        "start_date",
    ],
    "ext.graydon_shareholder": [
        "extract_date",
        "record_source",
        "shareholder_record_id",
        "bce",
        "holder_type",
        "holder_bce",
        "holder_name",
        "holder_birth_date",
        "pct",
    ],
    # Mock of the official bilingual street register of Brussels (UrbIS / BeSt-Address):
    # public reference data, every Brussels street in French and Dutch.
    "ext.street_register": [
        "extract_date",
        "record_source",
        "street_id",
        "postcode",
        "street_fr",
        "street_nl",
    ],
    "ext.rsr_registration": [
        "extract_date",
        "record_source",
        "rsr_id",
        "last_name",
        "first_name",
        "birth_date",
        "postcode",
        "registration_date",
        "reason_code",
        "reporting_insurer",
    ],
    "ext.friss_daily": [
        "file_date",
        "record_source",
        "claim_number",
        "friss_score",
        "friss_alerts",
    ],
}


def project_external(w: World, proj: Projector) -> dict[str, pd.DataFrame]:
    rng = random.Random(w.cfg.seed + 104729)
    rows: dict[str, list[dict]] = defaultdict(list)
    snapshot = proj.extracts[-1]  # Graydon: one full snapshot at the end of the horizon
    lenient = w.cfg.noise["CRM_APPS"]  # Graydon data is clean-ish

    for c in sorted(w.companies.values(), key=lambda c: c.bce):
        addr = w.addresses[c.address_id]
        nace_code, nace_label = refdata.NACE[c.kind]
        rows["ext.graydon_company"].append(
            {
                "extract_date": snapshot,
                "record_source": GRAYDON,
                "bce": format_bce(c.bce),
                "company_name": c.name,
                "legal_form": c.legal_form,
                "nace_code": nace_code,
                "nace_label": nace_label,
                "founding_date": c.founded,
                "employees": c.employees,
                "equity_eur": c.equity_eur,
                "payment_score": c.payment_score,
                "status": c.status,
                **noise.address_fields(rng, addr, "FR", lenient),
            }
        )
        proj.map(GRAYDON, "ext.graydon_company", format_bce(c.bce), "company", c.company_id)

    # vendor order (by company), never creation order: injected networks were created last
    directorships = sorted(
        w.directorships,
        key=lambda d: (
            w.companies[d.company_id].bce,
            d.start_date,
            w.persons[d.person_id].last_name,
        ),
    )
    for i, d in enumerate(directorships, start=1):
        p, c = w.persons[d.person_id], w.companies[d.company_id]
        key = f"GD{i:07d}"
        rows["ext.graydon_director"].append(
            {
                "extract_date": snapshot,
                "record_source": GRAYDON,
                "director_record_id": key,
                "bce": format_bce(c.bce),
                "first_name": noise.strip_accents(p.first_name)
                if rng.random() < 0.2
                else p.first_name,
                "last_name": p.last_name,
                "birth_date": p.birth_date if rng.random() < 0.7 else None,
                "role": d.role,
                "start_date": d.start_date,
            }
        )
        proj.map(GRAYDON, "ext.graydon_director", key, "person", p.person_id)

    shareholdings = sorted(
        w.shareholdings, key=lambda s: (w.companies[s.company_id].bce, -s.pct, s.holder_kind)
    )
    for i, s in enumerate(shareholdings, start=1):
        c = w.companies[s.company_id]
        key = f"GS{i:07d}"
        if s.holder_kind == "company":
            h = w.companies[s.holder_id]
            holder = {
                "holder_type": "company",
                "holder_bce": format_bce(h.bce),
                "holder_name": h.name,
                "holder_birth_date": None,
            }
        else:
            p = w.persons[s.holder_id]
            holder = {
                "holder_type": "person",
                "holder_bce": None,
                "holder_name": f"{p.first_name} {p.last_name}",
                "holder_birth_date": p.birth_date if rng.random() < 0.3 else None,
            }
        rows["ext.graydon_shareholder"].append(
            {
                "extract_date": snapshot,
                "record_source": GRAYDON,
                "shareholder_record_id": key,
                "bce": format_bce(c.bce),
                **holder,
                "pct": s.pct,
            }
        )
        proj.map(GRAYDON, "ext.graydon_shareholder", key, s.holder_kind, s.holder_id)

    # RSR: Datassur format, uppercase without accents, occasional typo
    for e in sorted(w.rsr, key=lambda e: (e.registration_date, e.rsr_id)):
        ident = e.identity
        last = noise.strip_accents(ident.last_name).upper()
        if rng.random() < 0.05:
            last = noise.typo(rng, last)
        rows["ext.rsr_registration"].append(
            {
                "extract_date": proj.extract_at(e.registration_date),
                "record_source": RSR,
                "rsr_id": e.rsr_id,
                "last_name": last,
                "first_name": noise.strip_accents(ident.first_name).upper(),
                "birth_date": ident.birth_date,
                "postcode": e.postcode,
                "registration_date": e.registration_date,
                "reason_code": e.reason,
                "reporting_insurer": f"INS{rng.randint(1, 40):03d}",
            }
        )
        if e.person_id:
            proj.map(RSR, "ext.rsr_registration", e.rsr_id, "person", e.person_id)

    # FRISS: one score per claim in the daily file of its report date. A weak, noisy signal:
    # fraud scores a bit higher on average, with a large overlap (FRISS is not ground truth).
    for c in sorted(w.claims.values(), key=lambda c: (c.report_date, c.claim_number)):
        pol = w.policies[c.policy_id]
        score = rng.gauss(50, 15) if c.is_fraud else rng.gauss(30, 14)
        alerts = []
        if (c.occurrence_date - pol.start_date).days <= 30:
            alerts.append("EARLY_CLAIM")
        if c.amount_claimed > 10_000:
            alerts.append("HIGH_AMOUNT")
        if (c.report_date - c.occurrence_date).days > 30:
            alerts.append("LATE_REPORT")
        rows["ext.friss_daily"].append(
            {
                "file_date": c.report_date,
                "record_source": FRISS,
                "claim_number": c.claim_number,
                "friss_score": int(min(99, max(1, score))),
                "friss_alerts": ";".join(alerts) or None,
            }
        )

    # Street register: derived deterministically from the world (no RNG draw, so adding it
    # changes nothing else in the dataset). Only bilingual (Brussels) localities need it.
    streets = sorted(
        {
            (a.locality.postcode, a.street_fr, a.street_nl)
            for a in w.addresses.values()
            if a.locality.language == "BI"
        }
    )
    for i, (postcode, fr, nl) in enumerate(streets, 1):
        rows["ext.street_register"].append(
            {
                "extract_date": snapshot,
                "record_source": URBIS,
                "street_id": f"BXL{i:05d}",
                "postcode": postcode,
                "street_fr": fr,
                "street_nl": nl,
            }
        )

    return {t: pd.DataFrame(rows[t], columns=cols) for t, cols in COLUMNS.items()}


def friss_files(friss: pd.DataFrame) -> dict[date, pd.DataFrame]:
    """Split ext.friss_daily into one daily file per file_date (the format FRISS delivers)."""
    return {
        d: g.drop(columns=["file_date", "record_source"])
        for d, g in friss.groupby("file_date", sort=True)
    }
