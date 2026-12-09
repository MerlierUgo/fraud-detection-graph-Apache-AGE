"""Reference data: Belgian localities (public NGI list), street names FR/NL, vehicles, companies."""

from __future__ import annotations

import csv
import random
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REF_DIR = Path(__file__).parent / "reference"


@dataclass(frozen=True)
class Locality:
    postcode: str
    locality_fr: str
    locality_nl: str
    municipality_fr: str
    municipality_nl: str
    region: str  # BXL | VL | WAL
    province: str
    language: str  # FR | NL | BI (bilingual Brussels)
    lat: float
    lon: float

    def locality_name(self, lang: str) -> str:
        first, second = (
            (self.locality_nl, self.locality_fr)
            if lang == "NL"
            else (self.locality_fr, self.locality_nl)
        )
        return first or second or self.municipality_name(lang)

    def municipality_name(self, lang: str) -> str:
        if lang == "NL":
            return self.municipality_nl or self.municipality_fr
        return self.municipality_fr or self.municipality_nl


_REGIONS = {
    "Région de Bruxelles-Capitale": "BXL",
    "Région flamande": "VL",
    "Région wallonne": "WAL",
}


def _language(official: str) -> str:
    if official.startswith("NL-FR"):
        return "BI"
    return "NL" if official.startswith("NL") else "FR"  # DE municipalities: FR is the 2nd language


# Real postcodes have 4 digits (1000-9999). bpost also lists special codes that are not
# places, e.g. 612 = Saint-Nicolas (letters to Sinterklaas): never use them for addresses.
_REAL_POSTCODE = re.compile(r"[1-9]\d{3}")


@lru_cache
def localities() -> tuple[Locality, ...]:
    path = REF_DIR / "be_localities.csv"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} is missing: run `make ref` (downloads the public list once)"
        )
    out = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["region"] not in _REGIONS or not _REAL_POSTCODE.fullmatch(r["postcode"]):
                continue
            out.append(
                Locality(
                    postcode=r["postcode"],
                    locality_fr=r["locality_fr"],
                    locality_nl=r["locality_nl"],
                    municipality_fr=r["municipality_fr"],
                    municipality_nl=r["municipality_nl"],
                    region=_REGIONS[r["region"]],
                    province=r["province"],
                    language=_language(r["official_language"]),
                    lat=float(r["lat"]),
                    lon=float(r["lon"]),
                )
            )
    return tuple(out)


@lru_cache
def localities_by_region() -> dict[str, tuple[Locality, ...]]:
    out: dict[str, list[Locality]] = {"BXL": [], "VL": [], "WAL": []}
    for loc in localities():
        out[loc.region].append(loc)
    return {k: tuple(v) for k, v in out.items()}


# Population shares (roughly Statbel): Flanders 58 %, Wallonia 32 %, Brussels 10 %.
REGION_WEIGHTS = {"VL": 0.58, "WAL": 0.32, "BXL": 0.10}
# Share of FR speakers among Brussels residents in the synthetic world.
BXL_FR_SHARE = 0.8

# ---------------------------------------------------------------- streets
# Street = (type, stem). Each stem has a FR and a NL form so that Brussels addresses can be
# written in both languages ("Rue de la Station" / "Stationsstraat").
STREET_TYPES = [
    # (fr, nl suffix, weight)
    ("Rue", "straat", 50),
    ("Avenue", "laan", 18),
    ("Chaussée", "steenweg", 6),
    ("Place", "plein", 5),
    ("Chemin", "weg", 6),
    ("Clos", "hof", 4),
    ("Drève", "dreef", 3),
    ("Allée", "dreef", 2),
    ("Sentier", "pad", 2),
    ("Boulevard", "lei", 4),
]

STREET_STEMS = [
    # (fr complement, nl stem)
    ("de la Station", "Stations"),
    ("de l'Église", "Kerk"),
    ("du Moulin", "Molen"),
    ("des Écoles", "School"),
    ("du Marché", "Markt"),
    ("des Tilleuls", "Linde"),
    ("des Roses", "Rozen"),
    ("du Château", "Kasteel"),
    ("de la Chapelle", "Kapel"),
    ("des Champs", "Veld"),
    ("du Bois", "Bos"),
    ("de la Source", "Bron"),
    ("des Prés", "Weide"),
    ("du Pont", "Brug"),
    ("des Chênes", "Eiken"),
    ("des Peupliers", "Populieren"),
    ("du Cimetière", "Kerkhof"),
    ("de la Fontaine", "Fontein"),
    ("du Stade", "Stadion"),
    ("des Jardins", "Tuin"),
    ("du Parc", "Park"),
    ("du Canal", "Vaart"),
    ("de la Paix", "Vrede"),
    ("de la Liberté", "Vrijheids"),
    ("du Commerce", "Handels"),
    ("des Fleurs", "Bloemen"),
    ("du Lac", "Meer"),
    ("de la Forêt", "Woud"),
    ("Neuve", "Nieuw"),
    ("Haute", "Hoog"),
    ("Royale", "Konings"),
    ("Albert Ier", "Albert I-"),
    ("Léopold II", "Leopold II-"),
    ("Reine Astrid", "Koningin Astrid"),
    ("Émile Vandervelde", "Emile Vandervelde"),
    ("Jules Destrée", "Jules Destrée"),
    ("Paul Janson", "Paul Janson"),
    ("Adolphe Max", "Adolphe Max"),
    ("Pieter Breughel", "Pieter Breughel"),
    ("de la Victoire", "Overwinning"),
]

# Famous real Brussels street pairs, mixed in for Brussels addresses.
BRUSSELS_STREETS = [
    ("Rue de la Loi", "Wetstraat"),
    ("Rue Neuve", "Nieuwstraat"),
    ("Avenue Louise", "Louizalaan"),
    ("Chaussée de Waterloo", "Waterloosesteenweg"),
    ("Chaussée d'Ixelles", "Elsensesteenweg"),
    ("Chaussée de Louvain", "Leuvensesteenweg"),
    ("Chaussée de Gand", "Gentsesteenweg"),
    ("Chaussée de Wavre", "Waversesteenweg"),
    ("Avenue de Tervueren", "Tervurenlaan"),
    ("Rue Royale", "Koningsstraat"),
    ("Rue Haute", "Hoogstraat"),
    ("Rue du Midi", "Zuidstraat"),
    ("Rue du Trône", "Troonstraat"),
    ("Rue des Bouchers", "Beenhouwersstraat"),
    ("Avenue de la Couronne", "Kroonlaan"),
    ("Boulevard du Jardin Botanique", "Kruidtuinlaan"),
    ("Place Flagey", "Flageyplein"),
    ("Rue de Flandre", "Vlaamsesteenweg"),
    ("Avenue Brugmann", "Brugmannlaan"),
    ("Rue Belliard", "Belliardstraat"),
]


def make_street(rng: random.Random, locality: Locality) -> tuple[str, str]:
    """Return (street_fr, street_nl). For monolingual areas both hold the local name."""
    if locality.region == "BXL" and rng.random() < 0.25:
        return rng.choice(BRUSSELS_STREETS)
    (fr_type, nl_suffix, _w) = rng.choices(STREET_TYPES, weights=[t[2] for t in STREET_TYPES])[0]
    fr_stem, nl_stem = rng.choice(STREET_STEMS)
    fr = f"{fr_type} {fr_stem}"
    # NL compounds: "Molen"+"straat", "Emile Vandervelde"+"laan", "Albert I-"+"laan"
    nl = f"{nl_stem}{nl_suffix}"
    if locality.language == "FR":
        return fr, fr
    if locality.language == "NL":
        return nl, nl
    return fr, nl


# ---------------------------------------------------------------- vehicles
# (make, model, WMI, weight in private fleet, weight in leasing fleet)
VEHICLES = [
    ("Volkswagen", "Golf", "WVW", 9, 8),
    ("Volkswagen", "Polo", "WVW", 6, 2),
    ("Volkswagen", "Tiguan", "WVG", 4, 4),
    ("BMW", "Serie 3", "WBA", 4, 10),
    ("BMW", "X1", "WBA", 2, 6),
    ("Audi", "A4", "WAU", 3, 9),
    ("Audi", "Q3", "WAU", 2, 5),
    ("Mercedes-Benz", "Classe C", "WDD", 3, 7),
    ("Peugeot", "208", "VF3", 7, 2),
    ("Peugeot", "3008", "VF3", 4, 3),
    ("Renault", "Clio", "VF1", 6, 1),
    ("Renault", "Captur", "VF1", 4, 2),
    ("Toyota", "Yaris", "JTD", 5, 2),
    ("Toyota", "C-HR", "JTN", 3, 2),
    ("Opel", "Corsa", "W0L", 5, 1),
    ("Skoda", "Octavia", "TMB", 4, 6),
    ("Ford", "Focus", "WF0", 4, 2),
    ("Citroen", "C3", "VF7", 5, 1),
    ("Volvo", "XC40", "YV1", 2, 6),
    ("Tesla", "Model 3", "5YJ", 1, 5),
    ("Dacia", "Sandero", "UU1", 5, 0),
    ("Kia", "Niro", "KNA", 2, 4),
]

EMAIL_DOMAINS = [
    "gmail.com",
    "hotmail.com",
    "outlook.com",
    "skynet.be",
    "telenet.be",
    "proximus.be",
    "yahoo.fr",
]

# ---------------------------------------------------------------- companies
LEGAL_FORMS = ["SRL", "SA", "SC", "ASBL", "SNC"]  # BV/NV in NL areas, see company_name()
LEGAL_FORMS_NL = {"SRL": "BV", "SA": "NV", "SC": "CV", "ASBL": "VZW", "SNC": "VOF"}
NACE = {
    "garage": ("45.200", "Entretien et réparation de véhicules automobiles"),
    "body_shop": ("45.200", "Entretien et réparation de véhicules automobiles"),
    "expert_firm": ("71.209", "Autres activités d'essais et d'analyses techniques"),
    "leasing": ("77.110", "Location et location-bail de voitures"),
    "broker": ("66.220", "Activités des agents et courtiers d'assurances"),
    "holding": ("70.100", "Activités des sièges sociaux"),
    "transport": ("49.410", "Transports routiers de fret"),
    "construction": ("41.201", "Construction de bâtiments résidentiels"),
    "retail": ("47.190", "Autre commerce de détail en magasin non spécialisé"),
    "consulting": ("70.220", "Conseil pour les affaires et autres conseils de gestion"),
    "cleaning": ("81.210", "Nettoyage courant des bâtiments"),
    "trading": ("46.900", "Commerce de gros non spécialisé"),
}
COMPANY_WORDS = {
    "garage": ["Garage", "Auto", "Carrosserie", "Car Service", "Autoservice", "Garage Central"],
    "body_shop": ["Carrosserie", "Body Repair", "Carrosserie Express", "Auto Plus"],
    "expert_firm": ["Expertises", "Bureau d'Expertise", "Expertisebureau", "Claims Experts"],
    "leasing": ["Lease", "Fleet", "Car Lease", "Mobility"],
    "broker": ["Assurances", "Verzekeringen", "Insurance Partners", "Courtage"],
    "holding": ["Holding", "Invest", "Participations", "Group"],
    "transport": ["Transport", "Logistics", "Trans"],
    "construction": ["Construct", "Bouw", "Rénovation", "Build"],
    "retail": ["Shop", "Market", "Distribution"],
    "consulting": ["Consulting", "Advisory", "Partners"],
    "cleaning": ["Clean", "Net Services", "Schoonmaak"],
    "trading": ["Trading", "Import Export", "Handel"],
}
