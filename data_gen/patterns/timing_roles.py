"""Family 'timing and roles': quick claim, re-application after refusal, role swap."""

from __future__ import annotations

from datetime import timedelta

from data_gen.factory import Factory
from data_gen.model import TruthRecord
from data_gen.patterns._common import (
    any_broker,
    auto_policy,
    clamp_end,
    horizon_date,
    identity_variant,
    plausible_amount,
)

FAMILY = "timing_roles"


def quick_claim(f: Factory) -> TruthRecord:
    """Claim 2-25 days after subscription, theft or fire (hard to verify), reported fast.
    Unlike an honest early claim: high-value hard-to-check incident, often a second one
    soon after."""
    p = f.loner()
    start = horizon_date(f, before_end=120)
    if f.rng.random() < 0.7:
        pol = auto_policy(f, p, start)
        incidents = ["theft", "fire", "theft"]
    else:
        pol = f.new_policy(
            "home",
            "person",
            p.person_id,
            start,
            broker_id=any_broker(f),
            risk_address_id=p.address_at(start),
        )
        incidents = ["theft", "fire"]
    claims = []
    occ = start + timedelta(days=f.rng.randint(2, 25))
    incident = f.rng.choice(incidents)
    claims.append(
        f.new_claim(
            pol,
            occ,
            incident_type=incident,
            amount=plausible_amount(f, incident, 1.6),
            report_delay_days=f.rng.randint(0, 2),
            fraud=True,
        ).claim_number
    )
    if f.rng.random() < 0.3:
        occ2 = clamp_end(f, occ + timedelta(days=f.rng.randint(20, 90)))
        claims.append(
            f.new_claim(
                pol,
                occ2,
                incident_type="material_damage",
                amount=plausible_amount(f, "material_damage"),
                fraud=True,
            ).claim_number
        )
    return f.record(
        "fraud",
        "QUICK_CLAIM",
        FAMILY,
        f"claim {(occ - start).days} days after subscription",
        {"person": [p.person_id], "policy": [pol.policy_id]},
        claims,
    )


def reapply_after_refusal(f: Factory) -> TruthRecord:
    """Refused (or terminated by the insurer), the person comes back under a slightly altered
    identity (spelling, compound first name, shifted birth date, new phone / e-mail, often
    another declared address), gets accepted, then claims."""
    p = f.loner()
    t_refusal = horizon_date(f, after_start=120, before_end=400)
    entity_policies = []
    if f.rng.random() < 0.5:
        old = auto_policy(f, p, f.cfg.start - timedelta(days=f.rng.randint(200, 1500)))
        for _ in range(f.rng.randint(1, 2)):  # the history that got them kicked out
            f.new_claim(old, f.rand_date(f.cfg.start, t_refusal - timedelta(days=10)))
        f.terminate(old, t_refusal, f.rng.choice(["insurer_claims", "insurer_fraud"]))
        entity_policies.append(old.policy_id)
        how = "terminated by the insurer"
    else:
        f.new_application(
            p,
            t_refusal,
            "auto",
            decision="refused",
            decision_reason=f.rng.choice(["claims_history", "fraud_suspicion"]),
            broker_id=any_broker(f),
        )
        how = "application refused"

    variant = identity_variant(f, p)
    declared = f.new_address().address_id if f.rng.random() < 0.6 else None  # a friend's address
    restart = t_refusal + timedelta(days=f.rng.randint(30, 200))
    new = auto_policy(f, p, restart, identity=variant, holder_address_id=declared)
    f.application_of_policy[new.policy_id].declared_claims_5y = 0  # "no prior claims"
    claims = []
    for _ in range(f.rng.randint(1, 2)):
        occ = f.rand_date(restart + timedelta(days=20), clamp_end(f, restart + timedelta(days=250)))
        incident = f.rng.choice(["material_damage", "theft"])
        claims.append(
            f.new_claim(
                new, occ, incident_type=incident, amount=plausible_amount(f, incident), fraud=True
            ).claim_number
        )
    entity_policies.append(new.policy_id)
    return f.record(
        "fraud",
        "REAPPLY_AFTER_REFUSAL",
        FAMILY,
        f"{how}, back {(restart - t_refusal).days} days later under an altered identity",
        {
            "person": [p.person_id],
            "policy": entity_policies,
            "address": [declared] if declared else [],
        },
        claims,
    )


def role_swap(f: Factory) -> TruthRecord:
    """A is insured and B third party in one accident; months later the roles are reversed."""
    a, b = f.loner(), f.loner()
    pa = auto_policy(f, a, horizon_date(f, before_end=500))
    pb = auto_policy(f, b, horizon_date(f, before_end=500))
    d1 = f.rand_date(
        max(pa.start_date, pb.start_date) + timedelta(days=15), f.cfg.end - timedelta(days=200)
    )
    c1 = f.new_claim(
        pa,
        d1,
        incident_type="material_damage",
        amount=plausible_amount(f, "material_damage"),
        third_party=b,
        fraud=True,
    )
    d2 = clamp_end(f, d1 + timedelta(days=f.rng.randint(60, 300)))
    c2 = f.new_claim(
        pb,
        d2,
        incident_type="material_damage",
        amount=plausible_amount(f, "material_damage"),
        third_party=a,
        fraud=True,
    )
    claims = [c1.claim_number, c2.claim_number]
    if f.rng.random() < 0.3 and d2 < f.cfg.end - timedelta(days=60):
        d3 = clamp_end(f, d2 + timedelta(days=f.rng.randint(40, 200)))
        claims.append(
            f.new_claim(
                pa,
                d3,
                incident_type="bodily_injury",
                amount=plausible_amount(f, "bodily_injury"),
                third_party=b,
                fraud=True,
            ).claim_number
        )
    return f.record(
        "fraud",
        "ROLE_SWAP",
        FAMILY,
        "insured and third party swap roles between claims",
        {"person": [a.person_id, b.person_id], "policy": [pa.policy_id, pb.policy_id]},
        claims,
    )
