"""Project the golden world into three noisy source systems, as monthly delta extracts.

Each stg row carries `extract_date` (the month-end extract it arrived in) and
`record_source`. A record appears in an extract when it is created or changed during
that month (status change, address move, premium indexation...). Several changes in
the same month collapse into the last state — exactly what a monthly CDC extract does.
That history is what the Data Vault satellites (hash_diff, insert-only) are made for.

Source keys (party_id, claim_party_id, ...) are local to each system and assigned in
chronological order: the same real person gets different keys in different systems,
and sometimes several keys in the same system (duplicates).
"""

from __future__ import annotations

import bisect
import calendar
import random
from collections import defaultdict
from datetime import date

import pandas as pd

from data_gen import noise
from data_gen.model import Claim, Policy, World

PA, CL, CRM = "POLICY_ADMIN", "CLAIMS_SYS", "CRM_APPS"
_META = ["extract_date", "record_source"]
_PERSON = ["first_name", "last_name", "birth_date"]
_ADDR = ["street", "house_number", "box", "postcode", "city"]

COLUMNS: dict[str, list[str]] = {
    "stg.pa_party": _META
    + [
        "party_id",
        "party_type",
        *_PERSON,
        "gender",
        "company_name",
        "bce",
        "phone",
        "email",
        *_ADDR,
        "language",
    ],
    "stg.pa_policy": _META
    + [
        "policy_number",
        "product",
        "holder_party_id",
        "pa_vehicle_id",
        "broker_code",
        "start_date",
        "end_date",
        "status",
        "termination_reason",
        "annual_premium",
        *[f"risk_{c}" for c in _ADDR],
    ],
    "stg.pa_vehicle": _META + ["pa_vehicle_id", "plate", "vin", "make", "model", "model_year"],
    "stg.pa_broker": _META + ["broker_code", "broker_name", "bce", "fsma_number", *_ADDR],
    "stg.cl_claim": _META
    + [
        "claim_number",
        "policy_number",
        "incident_type",
        "occurrence_date",
        "report_date",
        "occurrence_postcode",
        "occurrence_city",
        "amount_claimed",
        "amount_paid",
        "severity",
        "status",
        "closing_date",
        "garage_name",
        "garage_bce",
        "expert_name",
    ],
    "stg.cl_claim_party": _META
    + ["claim_party_id", "claim_number", "role", *_PERSON, "phone", *_ADDR, "plate"],
    "stg.cl_claim_vehicle": _META
    + ["claim_vehicle_id", "claim_number", "role", "plate", "vin", "make", "model"],
    "stg.crm_application": _META
    + [
        "application_id",
        "application_date",
        "product",
        *_PERSON,
        "phone",
        "email",
        *_ADDR,
        "plate",
        "vin",
        "broker_code",
        "declared_claims_5y",
        "status",
        "decision_date",
        "decision_reason",
        "policy_number",
    ],
}
KEYS: dict[str, str] = {
    "stg.pa_party": "party_id",
    "stg.pa_policy": "policy_number",
    "stg.pa_vehicle": "pa_vehicle_id",
    "stg.pa_broker": "broker_code",
    "stg.cl_claim": "claim_number",
    "stg.cl_claim_party": "claim_party_id",
    "stg.cl_claim_vehicle": "claim_vehicle_id",
    "stg.crm_application": "application_id",
}
ENTITY_MAP_COLUMNS = [
    "record_source",
    "source_table",
    "source_key",
    "extract_date",
    "entity_type",
    "golden_id",
]


def month_ends(start: date, end: date) -> list[date]:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(date(y, m, calendar.monthrange(y, m)[1]))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


class Projector:
    def __init__(self, world: World) -> None:
        self.w = world
        self.cfg = world.cfg
        # separate stream: tuning the noise never changes the golden world
        self.rng = random.Random(self.cfg.seed + 7919)
        self.extracts = month_ends(self.cfg.start, self.cfg.end)
        self.rows: dict[str, list[dict]] = defaultdict(list)
        self.entity_map: list[dict] = []
        self._seq: dict[str, int] = defaultdict(int)

    # ------------------------------------------------------------ plumbing
    def extract_at(self, d: date) -> date:
        """Records valid before the horizon arrive in the initial (first) extract."""
        i = bisect.bisect_left(self.extracts, d)
        return self.extracts[min(i, len(self.extracts) - 1)]

    def key(self, prefix: str, width: int = 7) -> str:
        self._seq[prefix] += 1
        return f"{prefix}{self._seq[prefix]:0{width}d}"

    def emit(self, table: str, source: str, valid_from: date, row: dict) -> date:
        ext = self.extract_at(valid_from)
        self.rows[table].append({"extract_date": ext, "record_source": source, **row})
        return ext

    def map(
        self,
        source: str,
        table: str,
        key: str,
        entity_type: str,
        golden_id: str,
        extract_date: date | None = None,
    ) -> None:
        self.entity_map.append(
            {
                "record_source": source,
                "source_table": table,
                "source_key": key,
                "extract_date": extract_date,
                "entity_type": entity_type,
                "golden_id": golden_id,
            }
        )

    def frames(self) -> dict[str, pd.DataFrame]:
        out = {}
        for table, cols in COLUMNS.items():
            df = pd.DataFrame(self.rows[table], columns=cols)
            # several changes in one month: the extract only shows the last state
            df = df.drop_duplicates(subset=[KEYS[table], "extract_date"], keep="last")
            out[table] = df.sort_values(["extract_date", KEYS[table]], kind="stable").reset_index(
                drop=True
            )
        return out

    def entity_map_frame(self) -> pd.DataFrame:
        """truth.entity_map: which golden entity each source record (version) refers to."""
        em = pd.DataFrame(self.entity_map, columns=ENTITY_MAP_COLUMNS).drop_duplicates()
        return em.sort_values(
            ["record_source", "source_table", "source_key", "entity_type"], kind="stable"
        ).reset_index(drop=True)

    # ------------------------------------------------------------ build
    def build(self) -> dict[str, pd.DataFrame]:
        self._claims_history = self._index_claim_history()
        self.project_brokers()
        self.project_policies()
        self.project_claims()
        self.project_applications()
        return self.frames()

    def _index_claim_history(self) -> dict[str, list[date]]:
        hist: dict[str, list[date]] = defaultdict(list)
        for c in self.w.claims.values():
            for p in c.parties:
                if p.role in ("insured", "driver"):
                    hist[p.person_id].append(c.occurrence_date)
        return hist

    # ------------------------------------------------------------ POLICY_ADMIN
    def project_brokers(self) -> None:
        first_policy: dict[str, date] = {}
        for pol in self.w.policies.values():
            if pol.broker_id:
                first_policy[pol.broker_id] = min(
                    first_policy.get(pol.broker_id, pol.start_date), pol.start_date
                )
        prof = self.cfg.noise[PA]
        for b in sorted(self.w.brokers.values(), key=lambda b: b.code):
            company = self.w.companies[b.company_id]
            addr = self.w.addresses[company.address_id]
            row = {
                "broker_code": b.code,
                "broker_name": noise.strip_accents(company.name).upper(),
                "bce": noise.bce(self.rng, company.bce, prof),
                "fsma_number": b.fsma_number,
                **noise.address_fields(self.rng, addr, "FR", prof),
            }
            self.emit("stg.pa_broker", PA, first_policy.get(b.broker_id, self.cfg.start), row)
            self.map(PA, "stg.pa_broker", b.code, "broker", b.broker_id)
            self.map(PA, "stg.pa_broker", b.code, "company", company.company_id)

    def project_policies(self) -> None:
        prof = self.cfg.noise[PA]
        party_of: dict[str, list[str]] = defaultdict(list)  # golden id -> PA party ids
        for pol in sorted(self.w.policies.values(), key=lambda p: (p.start_date, p.policy_number)):
            party_id = self._pa_party(pol, party_of)
            pa_vehicle_id = None
            if pol.vehicle_id:
                v = self.w.vehicles[pol.vehicle_id]
                pa_vehicle_id = self.key("PAV")
                self.emit(
                    "stg.pa_vehicle",
                    PA,
                    pol.start_date,
                    {
                        "pa_vehicle_id": pa_vehicle_id,
                        "plate": noise.plate(self.rng, v.plate_at(pol.start_date), prof),
                        "vin": noise.vin(self.rng, v.vin, prof),
                        "make": v.make.upper(),
                        "model": v.model.upper(),
                        "model_year": v.year,
                    },
                )
                self.map(PA, "stg.pa_vehicle", pa_vehicle_id, "vehicle", v.vehicle_id)
            risk = {f"risk_{c}": None for c in _ADDR}
            if pol.risk_address_id:
                lang = (
                    self.w.persons[pol.holder_id].language if pol.holder_kind == "person" else "FR"
                )
                risk = noise.address_fields(
                    self.rng, self.w.addresses[pol.risk_address_id], lang, prof, prefix="risk_"
                )
                self.map(PA, "stg.pa_policy", pol.policy_number, "address", pol.risk_address_id)
            broker_code = self.w.brokers[pol.broker_id].code if pol.broker_id else None
            base = {
                "policy_number": pol.policy_number,
                "product": pol.product,
                "holder_party_id": party_id,
                "pa_vehicle_id": pa_vehicle_id,
                "broker_code": broker_code,
                "start_date": pol.start_date,
                **risk,
            }
            self.map(PA, "stg.pa_policy", pol.policy_number, "policy", pol.policy_id)
            premium = pol.annual_premium
            last_day = min(pol.end_date or self.cfg.end, self.cfg.end)
            self.emit(
                "stg.pa_policy",
                PA,
                pol.start_date,
                {
                    **base,
                    "end_date": None,
                    "status": "active",
                    "termination_reason": None,
                    "annual_premium": premium,
                },
            )
            for year in range(pol.start_date.year + 1, last_day.year + 1):  # yearly indexation
                premium = round(premium * self.rng.uniform(1.02, 1.06), 2)
                self.emit(
                    "stg.pa_policy",
                    PA,
                    date(year, 1, 1),
                    {
                        **base,
                        "end_date": None,
                        "status": "active",
                        "termination_reason": None,
                        "annual_premium": premium,
                    },
                )
            if pol.end_date and pol.end_date <= self.cfg.end:
                self.emit(
                    "stg.pa_policy",
                    PA,
                    pol.end_date,
                    {
                        **base,
                        "end_date": pol.end_date,
                        "status": "terminated",
                        "termination_reason": pol.termination_reason,
                        "annual_premium": premium,
                    },
                )

    def _pa_party(self, pol: Policy, party_of: dict[str, list[str]]) -> str:
        prof = self.cfg.noise[PA]
        if pol.holder_kind == "company":
            if party_of[pol.holder_id]:
                return party_of[pol.holder_id][0]
            c = self.w.companies[pol.holder_id]
            pid = self.key("PAP")
            addr = self.w.addresses[c.address_id]
            ext = self.emit(
                "stg.pa_party",
                PA,
                pol.start_date,
                {
                    "party_id": pid,
                    "party_type": "C",
                    "first_name": None,
                    "last_name": None,
                    "birth_date": None,
                    "gender": None,
                    "company_name": noise.strip_accents(f"{c.name} {c.legal_form}").upper(),
                    "bce": noise.bce(self.rng, c.bce, prof),
                    "phone": None,
                    "email": None,
                    **noise.address_fields(self.rng, addr, "FR", prof),
                    "language": None,
                },
            )
            self.map(PA, "stg.pa_party", pid, "company", c.company_id)
            self.map(PA, "stg.pa_party", pid, "address", addr.address_id, ext)
            party_of[pol.holder_id].append(pid)
            return pid

        person = self.w.persons[pol.holder_id]
        override = pol.holder_identity is not None or pol.holder_address_id is not None
        existing = party_of[person.person_id]
        if existing and not override and self.rng.random() < 0.85:
            return existing[0]
        pid = self.key("PAP")
        ident = noise.person_fields(self.rng, pol.holder_identity or person.identity, prof)
        static = {
            "party_id": pid,
            "party_type": "P",
            **{k: ident[k] for k in _PERSON},
            "gender": person.gender,
            "company_name": None,
            "bce": None,
            "phone": ident["phone"],
            "email": ident["email"],
            "language": person.language,
        }
        self.map(PA, "stg.pa_party", pid, "person", person.person_id)
        versions = [(pol.start_date, pol.holder_address_id or person.address_at(pol.start_date))]
        if not override:  # the system follows real moves; a declared fake address never moves
            versions += [(d, aid) for d, aid in person.addresses if d > pol.start_date]
        for valid_from, aid in versions:
            addr = noise.address_fields(self.rng, self.w.addresses[aid], person.language, prof)
            ext = self.emit("stg.pa_party", PA, valid_from, {**static, **addr})
            self.map(PA, "stg.pa_party", pid, "address", aid, ext)
        if not override:
            existing.append(pid)
        return pid

    # ------------------------------------------------------------ CLAIMS_SYS
    def project_claims(self) -> None:
        prof = self.cfg.noise[CL]
        for c in sorted(self.w.claims.values(), key=lambda c: (c.report_date, c.claim_number)):
            pol = self.w.policies[c.policy_id]
            lang = self._claim_language(c, pol)
            base = {
                "claim_number": c.claim_number,
                "policy_number": pol.policy_number,
                "incident_type": c.incident_type,
                "occurrence_date": c.occurrence_date,
                "report_date": c.report_date,
                "occurrence_postcode": c.locality.postcode,
                "occurrence_city": c.locality.locality_name(lang),
                "amount_claimed": c.amount_claimed,
                "severity": c.severity,
                **self._garage_expert(c),
            }
            self.emit(
                "stg.cl_claim",
                CL,
                c.report_date,
                {**base, "amount_paid": None, "status": "open", "closing_date": None},
            )
            if c.decision_date:
                self.emit(
                    "stg.cl_claim",
                    CL,
                    c.decision_date,
                    {
                        **base,
                        "amount_paid": c.amount_paid,
                        "status": c.status,
                        "closing_date": c.decision_date,
                    },
                )
            self.map(CL, "stg.cl_claim", c.claim_number, "claim", c.claim_id)
            if c.garage_id:
                self.map(CL, "stg.cl_claim", c.claim_number, "company", c.garage_id)
            if c.expert_id:
                self.map(CL, "stg.cl_claim", c.claim_number, "expert", c.expert_id)

            for party in c.parties:
                person = self.w.persons[party.person_id]
                key = self.key("CLP")
                ident = noise.person_fields(
                    self.rng,
                    party.identity or person.identity,
                    prof,
                    missing_dob_factor=2.5 if party.role == "witness" else 1.0,
                )
                aid = party.address_id or person.address_at(c.occurrence_date)
                plate = None
                if party.vehicle_id:
                    plate = noise.plate(
                        self.rng,
                        self.w.vehicles[party.vehicle_id].plate_at(c.occurrence_date),
                        prof,
                    )
                ext = self.emit(
                    "stg.cl_claim_party",
                    CL,
                    c.report_date,
                    {
                        "claim_party_id": key,
                        "claim_number": c.claim_number,
                        "role": party.role,
                        **{k: ident[k] for k in _PERSON},
                        "phone": ident["phone"],
                        **noise.address_fields(
                            self.rng, self.w.addresses[aid], person.language, prof
                        ),
                        "plate": plate,
                    },
                )
                self.map(CL, "stg.cl_claim_party", key, "person", person.person_id)
                self.map(CL, "stg.cl_claim_party", key, "address", aid, ext)

            for vehicle_id, role in c.vehicles:
                v = self.w.vehicles[vehicle_id]
                key = self.key("CLV")
                vin = (
                    None
                    if (role == "third_party" and self.rng.random() < 0.5)
                    else noise.vin(self.rng, v.vin, prof)
                )
                self.emit(
                    "stg.cl_claim_vehicle",
                    CL,
                    c.report_date,
                    {
                        "claim_vehicle_id": key,
                        "claim_number": c.claim_number,
                        "role": role,
                        "plate": noise.plate(self.rng, v.plate_at(c.occurrence_date), prof),
                        "vin": vin,
                        "make": v.make,
                        "model": v.model,
                    },
                )
                self.map(CL, "stg.cl_claim_vehicle", key, "vehicle", vehicle_id)

    def _claim_language(self, c: Claim, pol: Policy) -> str:
        if pol.holder_kind == "person":
            return self.w.persons[pol.holder_id].language
        return "NL" if c.locality.language == "NL" else "FR"

    def _garage_expert(self, c: Claim) -> dict:
        prof = self.cfg.noise[CL]
        out = {"garage_name": None, "garage_bce": None, "expert_name": None}
        if c.garage_id:
            g = self.w.companies[c.garage_id]
            name = g.name if self.rng.random() < 0.6 else f"{g.name} {g.legal_form}"
            out["garage_name"] = name.upper() if noise.hit(self.rng, 0.3) else name
            out["garage_bce"] = (
                None if self.rng.random() < 0.15 else noise.bce(self.rng, g.bce, prof)
            )
        if c.expert_id:
            e = self.w.experts[c.expert_id]
            out["expert_name"] = self.rng.choice(
                [
                    f"{e.first_name} {e.last_name}",
                    f"{e.first_name[0]}. {e.last_name}",
                    f"{e.last_name.upper()} {e.first_name}",
                ]
            )
        return out

    # ------------------------------------------------------------ CRM_APPS
    def project_applications(self) -> None:
        prof = self.cfg.noise[CRM]
        policies = self.w.policies
        for app in sorted(
            self.w.applications.values(), key=lambda a: (a.application_date, a.application_id)
        ):
            person = self.w.persons[app.person_id]
            key = self.key("APP")
            ident = noise.person_fields(self.rng, app.identity or person.identity, prof)
            addr = noise.address_fields(
                self.rng, self.w.addresses[app.address_id], person.language, prof
            )
            declared = app.declared_claims_5y
            if declared is None:
                lo = date(app.application_date.year - 5, app.application_date.month, 1)
                declared = sum(
                    1
                    for d in self._claims_history[person.person_id]
                    if lo <= d < app.application_date
                )
                if declared and self.rng.random() < 0.05:  # honest people forget one, too
                    declared -= 1
            plate = vin = None
            if app.vehicle_id:
                v = self.w.vehicles[app.vehicle_id]
                plate = noise.plate(self.rng, v.plate_at(app.application_date), prof)
                vin = noise.vin(self.rng, v.vin, prof) if self.rng.random() < 0.7 else None
                self.map(CRM, "stg.crm_application", key, "vehicle", v.vehicle_id)
            base = {
                "application_id": key,
                "application_date": app.application_date,
                "product": app.product,
                **{k: ident[k] for k in _PERSON},
                "phone": ident["phone"],
                "email": ident["email"],
                **addr,
                "plate": plate,
                "vin": vin,
                "broker_code": self.w.brokers[app.broker_id].code if app.broker_id else None,
                "declared_claims_5y": declared,
            }
            ext = self.emit(
                "stg.crm_application",
                CRM,
                app.application_date,
                {
                    **base,
                    "status": "submitted",
                    "decision_date": None,
                    "decision_reason": None,
                    "policy_number": None,
                },
            )
            self.emit(
                "stg.crm_application",
                CRM,
                app.decision_date,
                {
                    **base,
                    "status": app.decision,
                    "decision_date": app.decision_date,
                    "decision_reason": app.decision_reason,
                    "policy_number": policies[app.policy_id].policy_number
                    if app.policy_id
                    else None,
                },
            )
            self.map(CRM, "stg.crm_application", key, "person", person.person_id)
            self.map(CRM, "stg.crm_application", key, "address", app.address_id, ext)
            if app.policy_id:
                self.map(CRM, "stg.crm_application", key, "policy", app.policy_id)
