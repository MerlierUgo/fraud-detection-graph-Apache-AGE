"""Declarative model of the raw vault: which hubs / links / satellites exist and how each
staging table feeds them. The loader (vault.loader) turns this metadata into SQL.

Why metadata instead of one hand-written INSERT per table? Data Vault loads are
*repetitive by design*: every hub load, every link load, every satellite load has the same
shape. Real teams generate them (dbt + AutomateDV / datavault4dbt on Snowflake, WhereScape,
VaultSpeed...). Writing the pattern once and the mapping here keeps the 30+ loads consistent.

The DDL itself (sql/raw_vault/*.sql) is hand-written and commented for readability;
tests/vault/test_model.py checks that it matches this metadata column for column.

Conventions (see docs/data_vault.md for the reasoning):
* hash keys: MD5 hex (char(32)) of the normalised business key, `||` between parts;
* hub business key normalisation = trim + upper (hard rule only), except the BCE (company
  number) whose *format* is unified (digits only, 10 digits): documented deviation;
* a link row is written only when all its hub keys are present (no zero / ghost keys);
* satellites: one per source table, hash_diff over all descriptive columns, insert-only,
  a new row only when the hash_diff differs from the latest row of that key.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# --------------------------------------------------------------------------------- hubs


@dataclass(frozen=True)
class Hub:
    name: str  # table raw_vault.hub_<name>, hash key column <name>_hk
    bk_columns: tuple[str, ...]  # business key columns stored in the hub
    normalise: str = "default"  # default (trim+upper) | bce
    collision_code: bool = False  # first bk column is a key-domain code (PA, CL, ...)

    @property
    def table(self) -> str:
        return f"hub_{self.name}"

    @property
    def hk(self) -> str:
        return f"{self.name}_hk"


HUBS: dict[str, Hub] = {
    h.name: h
    for h in [
        Hub("policy", ("policy_number",)),
        Hub("claim", ("claim_number",)),
        Hub("broker", ("broker_code",)),
        Hub("application", ("application_id",)),
        Hub("company", ("bce",), normalise="bce"),
        # persons / organisations as *recorded by each system*: no shared person key exists
        Hub("party", ("key_domain", "party_key"), collision_code=True),
        # vehicles as recorded by each system: VIN is often missing or mistyped
        Hub("vehicle", ("key_domain", "vehicle_key"), collision_code=True),
    ]
}

# Key domains of the collision-coded hubs (part of the business key, hence of the hash).
KEY_DOMAINS = {
    "PA": "POLICY_ADMIN party_id / pa_vehicle_id",
    "CL": "CLAIMS_SYS claim_party_id / claim_vehicle_id",
    "CRM": "CRM_APPS application_id (applicant, declared vehicle)",
    "GRAYDON_DIR": "Graydon director_record_id",
    "GRAYDON_SH": "Graydon shareholder_record_id (person shareholders)",
    "RSR": "RSR rsr_id",
}


# ------------------------------------------------------------------- source mappings


@dataclass(frozen=True)
class Key:
    """How one staging row produces one hub key."""

    hub: str
    column: str  # SQL expression over the staging row giving the raw key (NULL = no key)
    domain: str | None = None  # key domain for collision-coded hubs


@dataclass(frozen=True)
class Link:
    name: str  # table raw_vault.link_<name>
    hubs: tuple[tuple[str, str], ...]  # (link column without _hk, key alias in the source)
    dependent_keys: tuple[str, ...] = ()  # dependent child keys (part of the link hash)

    @property
    def table(self) -> str:
        return f"link_{self.name}"

    @property
    def hk(self) -> str:
        return f"{self.name}_hk"


@dataclass(frozen=True)
class Sat:
    name: str  # table raw_vault.sat_<name>
    parent: str  # key alias (hub) or link name (link satellite)
    columns: tuple[str, ...]  # descriptive columns, copied as-is from staging

    @property
    def table(self) -> str:
        return f"sat_{self.name}"


@dataclass(frozen=True)
class Source:
    table: str  # schema.table in stg / ext
    keys: dict[str, Key]  # alias -> key
    links: tuple[Link, ...] = ()
    sats: tuple[Sat, ...] = ()
    date_column: str = "extract_date"  # becomes load_dts
    where: str | None = None  # optional row filter

    def parent_of(self, sat: Sat) -> tuple[str, str]:
        """(kind, name): ('hub', alias) or ('link', link name)."""
        if sat.parent in self.keys:
            return "hub", sat.parent
        if any(lk.name == sat.parent for lk in self.links):
            return "link", sat.parent
        raise ValueError(f"{self.table}: unknown parent {sat.parent!r} for sat {sat.name}")


ADDRESS = ("street", "house_number", "box", "postcode", "city")

SOURCES: tuple[Source, ...] = (
    # ------------------------------------------------------------------ POLICY_ADMIN
    Source(
        "stg.pa_party",
        keys={
            "party": Key("party", "party_id", "PA"),
            "company": Key("company", "bce"),
        },
        links=(Link("party_company", (("party", "party"), ("company", "company"))),),
        sats=(
            Sat(
                "party_pa",
                "party",
                ("party_type", "first_name", "last_name", "birth_date", "gender",
                 "company_name", "bce", "phone", "email", *ADDRESS, "language"),
            ),
        ),
    ),
    Source(
        "stg.pa_policy",
        keys={
            "policy": Key("policy", "policy_number"),
            "holder": Key("party", "holder_party_id", "PA"),
            "vehicle": Key("vehicle", "pa_vehicle_id", "PA"),
            "broker": Key("broker", "broker_code"),
        },
        links=(
            Link("policy_holder", (("policy", "policy"), ("party", "holder"))),
            Link("policy_vehicle", (("policy", "policy"), ("vehicle", "vehicle"))),
            Link("policy_broker", (("policy", "policy"), ("broker", "broker"))),
        ),
        sats=(
            Sat(
                "policy_pa",
                "policy",
                ("product", "start_date", "end_date", "status", "termination_reason",
                 "annual_premium", "risk_street", "risk_house_number", "risk_box",
                 "risk_postcode", "risk_city"),
            ),
        ),
    ),
    Source(
        "stg.pa_vehicle",
        keys={"vehicle": Key("vehicle", "pa_vehicle_id", "PA")},
        sats=(Sat("vehicle_pa", "vehicle", ("plate", "vin", "make", "model", "model_year")),),
    ),
    Source(
        "stg.pa_broker",
        keys={"broker": Key("broker", "broker_code"), "company": Key("company", "bce")},
        links=(Link("broker_company", (("broker", "broker"), ("company", "company"))),),
        sats=(Sat("broker_pa", "broker", ("broker_name", "bce", "fsma_number", *ADDRESS)),),
    ),
    # -------------------------------------------------------------------- CLAIMS_SYS
    Source(
        "stg.cl_claim",
        keys={
            "claim": Key("claim", "claim_number"),
            "policy": Key("policy", "policy_number"),
            "garage": Key("company", "garage_bce"),
        },
        links=(
            Link("claim_policy", (("claim", "claim"), ("policy", "policy"))),
            Link("claim_garage", (("claim", "claim"), ("company", "garage"))),
        ),
        sats=(
            Sat(
                "claim_cl",
                "claim",
                ("incident_type", "occurrence_date", "report_date", "occurrence_postcode",
                 "occurrence_city", "amount_claimed", "amount_paid", "severity", "status",
                 "closing_date", "garage_name", "garage_bce", "expert_name"),
            ),
        ),
    ),
    Source(
        "stg.cl_claim_party",
        keys={
            "claim": Key("claim", "claim_number"),
            "party": Key("party", "claim_party_id", "CL"),
        },
        links=(Link("claim_party", (("claim", "claim"), ("party", "party")), ("role",)),),
        sats=(
            Sat(
                "party_cl",
                "party",
                ("first_name", "last_name", "birth_date", "phone", *ADDRESS, "plate"),
            ),
        ),
    ),
    Source(
        "stg.cl_claim_vehicle",
        keys={
            "claim": Key("claim", "claim_number"),
            "vehicle": Key("vehicle", "claim_vehicle_id", "CL"),
        },
        links=(Link("claim_vehicle", (("claim", "claim"), ("vehicle", "vehicle")), ("role",)),),
        sats=(Sat("vehicle_cl", "vehicle", ("plate", "vin", "make", "model")),),
    ),
    # ---------------------------------------------------------------------- CRM_APPS
    Source(
        "stg.crm_application",
        keys={
            "application": Key("application", "application_id"),
            "applicant": Key("party", "application_id", "CRM"),
            # a vehicle mention only when the application declares one
            "vehicle": Key(
                "vehicle",
                "CASE WHEN plate IS NOT NULL OR vin IS NOT NULL THEN application_id END",
                "CRM",
            ),
            "broker": Key("broker", "broker_code"),
            "policy": Key("policy", "policy_number"),
        },
        links=(
            Link("application_party", (("application", "application"), ("party", "applicant"))),
            Link("application_vehicle", (("application", "application"), ("vehicle", "vehicle"))),
            Link("application_broker", (("application", "application"), ("broker", "broker"))),
            Link("application_policy", (("application", "application"), ("policy", "policy"))),
        ),
        sats=(
            Sat(
                "application_crm",
                "application",
                ("application_date", "product", "declared_claims_5y", "status",
                 "decision_date", "decision_reason"),
            ),
            Sat(
                "party_crm",
                "applicant",
                ("first_name", "last_name", "birth_date", "phone", "email", *ADDRESS),
            ),
            Sat("vehicle_crm", "vehicle", ("plate", "vin")),
        ),
    ),
    # ----------------------------------------------------------------------- Graydon
    Source(
        "ext.graydon_company",
        keys={"company": Key("company", "bce")},
        sats=(
            Sat(
                "company_graydon",
                "company",
                ("company_name", "legal_form", "nace_code", "nace_label", "founding_date",
                 "employees", "equity_eur", "payment_score", "status", *ADDRESS),
            ),
        ),
    ),
    Source(
        "ext.graydon_director",
        keys={
            "company": Key("company", "bce"),
            "director": Key("party", "director_record_id", "GRAYDON_DIR"),
        },
        links=(Link("company_director", (("company", "company"), ("party", "director"))),),
        sats=(
            Sat("party_graydon_dir", "director", ("first_name", "last_name", "birth_date")),
            Sat("company_director_graydon", "company_director", ("role", "start_date")),
        ),
    ),
    Source(
        "ext.graydon_shareholder",
        keys={
            "company": Key("company", "bce"),
            "owner_company": Key(
                "company", "CASE WHEN holder_type = 'company' THEN holder_bce END"
            ),
            "owner_person": Key(
                "party",
                "CASE WHEN holder_type = 'person' THEN shareholder_record_id END",
                "GRAYDON_SH",
            ),
        },
        links=(
            Link(
                "company_owner_company",
                (("company", "company"), ("owner_company", "owner_company")),
            ),
            Link("company_owner_person", (("company", "company"), ("party", "owner_person"))),
        ),
        sats=(
            Sat("party_graydon_sh", "owner_person", ("holder_name", "holder_birth_date")),
            Sat("company_owner_company_graydon", "company_owner_company", ("pct",)),
            Sat("company_owner_person_graydon", "company_owner_person", ("pct",)),
        ),
    ),
    # --------------------------------------------------------------------------- RSR
    Source(
        "ext.rsr_registration",
        keys={"party": Key("party", "rsr_id", "RSR")},
        sats=(
            Sat(
                "party_rsr",
                "party",
                ("last_name", "first_name", "birth_date", "postcode", "registration_date",
                 "reason_code", "reporting_insurer"),
            ),
        ),
    ),
    # ------------------------------------------------------------------------- FRISS
    Source(
        "ext.friss_daily",
        keys={"claim": Key("claim", "claim_number")},
        sats=(Sat("claim_friss", "claim", ("friss_score", "friss_alerts")),),
        date_column="file_date",
    ),
)  # fmt: skip


@dataclass(frozen=True)
class LinkDef:
    """A link table as created in the database (the union of its source mappings)."""

    name: str
    hub_columns: tuple[tuple[str, str], ...]  # (column prefix, hub name)
    dependent_keys: tuple[str, ...] = ()
    sources: list[str] = field(default_factory=list)


def link_defs() -> dict[str, LinkDef]:
    out: dict[str, LinkDef] = {}
    for src in SOURCES:
        for lk in src.links:
            cols = tuple((col, src.keys[alias].hub) for col, alias in lk.hubs)
            d = out.setdefault(lk.name, LinkDef(lk.name, cols, lk.dependent_keys))
            if d.hub_columns != cols or d.dependent_keys != lk.dependent_keys:
                raise ValueError(f"link {lk.name} defined differently in {src.table}")
            d.sources.append(src.table)
    return out


def sat_parent_column(src: Source, sat: Sat) -> str:
    kind, name = src.parent_of(sat)
    return f"{src.keys[name].hub}_hk" if kind == "hub" else f"{name}_hk"


def expected_tables() -> dict[str, list[str]]:
    """raw_vault table -> column names, in DDL order (the contract checked against the DB)."""
    out: dict[str, list[str]] = {}
    for h in HUBS.values():
        out[h.table] = [h.hk, *h.bk_columns, "load_dts", "record_source"]
    for ld in link_defs().values():
        hks = [f"{col}_hk" for col, _ in ld.hub_columns]
        out[f"link_{ld.name}"] = [f"{ld.name}_hk", *hks, *ld.dependent_keys,
                                  "load_dts", "record_source"]  # fmt: skip
    for src in SOURCES:
        for sat in src.sats:
            parent = sat_parent_column(src, sat)
            out[sat.table] = [parent, "load_dts", "record_source", "hash_diff", *sat.columns]
    return out


def validate() -> None:
    """Fail fast on modelling mistakes (unknown hub, duplicate sat, missing domain...)."""
    sats: set[str] = set()
    for src in SOURCES:
        for alias, key in src.keys.items():
            hub = HUBS.get(key.hub)
            if hub is None:
                raise ValueError(f"{src.table}.{alias}: unknown hub {key.hub}")
            if hub.collision_code != (key.domain is not None):
                raise ValueError(f"{src.table}.{alias}: key domain required iff collision code")
            if key.domain is not None and key.domain not in KEY_DOMAINS:
                raise ValueError(f"{src.table}.{alias}: unknown key domain {key.domain}")
        for lk in src.links:
            for _, alias in lk.hubs:
                if alias not in src.keys:
                    raise ValueError(f"{src.table}: link {lk.name} uses unknown key {alias}")
        for sat in src.sats:
            src.parent_of(sat)
            if sat.name in sats:
                raise ValueError(f"satellite {sat.name} fed by two sources")
            sats.add(sat.name)
    link_defs()


validate()
