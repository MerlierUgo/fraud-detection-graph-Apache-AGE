"""Generator configuration: volumes, horizon, noise rates. Everything derives from `seed`."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

PROFILES: dict[str, dict] = {
    # fast loop for tests and day-to-day work
    "dev": {"n_claims": 2_000},
    # closer to a realistic book for performance work (phase 4+)
    "full": {"n_claims": 20_000},
}


@dataclass(frozen=True)
class NoiseProfile:
    """Data-quality traits of one source system (probabilities per record)."""

    typo: float  # one keyboard error in first or last name
    swap_names: float  # first / last name inverted
    dob_jitter: float  # birth date off by a day, day/month swapped, or year +-1
    missing_dob: float
    missing_phone: float
    missing_email: float
    strip_accents: float  # é -> e (also applies to streets / cities)
    uppercase: float  # legacy mainframe style
    other_language: float  # Brussels: address written in the other official language
    municipality_instead_of_locality: float  # "Bruxelles" instead of "Laeken"
    street_abbreviation: float  # "Av.", "Ch.", "str."
    box_in_house_number: float  # "12 bte 3" instead of house_number=12, box=3
    missing_box: float  # box forgotten: building units collapse into one address
    plate_format: float  # 1ABC123 / 1 ABC 123 instead of 1-ABC-123
    plate_typo: float
    vin_typo: float
    bce_format: float  # BCE without dots, without leading 0, with BE prefix


NOISE: dict[str, NoiseProfile] = {
    # Policy administration: legacy system, uppercase without accents, but careful input.
    "POLICY_ADMIN": NoiseProfile(
        typo=0.02,
        swap_names=0.005,
        dob_jitter=0.01,
        missing_dob=0.0,
        missing_phone=0.25,
        missing_email=0.45,
        strip_accents=1.0,
        uppercase=1.0,
        other_language=0.15,
        municipality_instead_of_locality=0.10,
        street_abbreviation=0.10,
        box_in_house_number=0.10,
        missing_box=0.10,
        plate_format=0.30,
        plate_typo=0.005,
        vin_typo=0.01,
        bce_format=0.40,
    ),
    # Claims system: typed in a hurry by handlers, from phone calls and accident reports.
    "CLAIMS_SYS": NoiseProfile(
        typo=0.06,
        swap_names=0.03,
        dob_jitter=0.04,
        missing_dob=0.20,
        missing_phone=0.30,
        missing_email=1.0,
        strip_accents=0.30,
        uppercase=0.10,
        other_language=0.30,
        municipality_instead_of_locality=0.20,
        street_abbreviation=0.20,
        box_in_house_number=0.35,
        missing_box=0.30,
        plate_format=0.50,
        plate_typo=0.02,
        vin_typo=0.03,
        bce_format=0.60,
    ),
    # Online applications: typed by the customer (or the broker).
    "CRM_APPS": NoiseProfile(
        typo=0.03,
        swap_names=0.02,
        dob_jitter=0.02,
        missing_dob=0.0,
        missing_phone=0.05,
        missing_email=0.05,
        strip_accents=0.10,
        uppercase=0.02,
        other_language=0.20,
        municipality_instead_of_locality=0.10,
        street_abbreviation=0.15,
        box_in_house_number=0.20,
        missing_box=0.15,
        plate_format=0.40,
        plate_typo=0.01,
        vin_typo=0.02,
        bce_format=0.30,
    ),
}


@dataclass(frozen=True)
class GenConfig:
    n_claims: int = 2_000
    fraud_rate: float = 0.03  # share of claims touched by an injected fraud pattern
    seed: int = 42
    start: date = date(2023, 1, 1)
    end: date = date(2025, 12, 31)
    out_dir: Path = Path("data/generated")
    noise: dict[str, NoiseProfile] = field(default_factory=lambda: dict(NOISE))

    def __post_init__(self) -> None:
        if self.n_claims < 200:
            raise ValueError("n_claims must be >= 200 (every pattern needs room)")
        if not 0 < self.fraud_rate < 0.5:
            raise ValueError("fraud_rate must be in ]0, 0.5[")
        if self.start >= self.end:
            raise ValueError("start must be before end")

    @classmethod
    def from_profile(cls, profile: str = "dev", **overrides) -> GenConfig:
        if profile not in PROFILES:
            raise ValueError(f"Unknown profile {profile!r}, choose from {sorted(PROFILES)}")
        clean = {k: v for k, v in overrides.items() if v is not None}
        return replace(cls(), **{**PROFILES[profile], **clean})

    @property
    def run_dir(self) -> Path:
        return self.out_dir / f"seed{self.seed}_n{self.n_claims}_fr{round(self.fraud_rate * 1000)}"
