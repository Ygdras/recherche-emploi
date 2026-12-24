"""Format commun d'une offre, quelle que soit la source."""
from dataclasses import dataclass, field, asdict


@dataclass
class Offre:
    source: str            # "France Travail", "France Travail (site)", "Adzuna", "Meteojob", "Service public",
                           # "LinkedIn", "Bot", "Manuel", ou une entreprise ("Lidl"…)
    source_id: str
    titre: str
    entreprise: str = ""
    lieu: str = ""
    lat: float | None = None
    lon: float | None = None
    contrat: str = "Autre"  # une valeur de config.CONTRATS
    contrat_detail: str = ""
    salaire_texte: str = ""
    salaire_min: float | None = None   # brut annuel en euros
    salaire_max: float | None = None
    description: str = ""
    url: str = ""
    email_contact: str = ""
    date_publication: str = ""
    # calculés
    trajet_min: float | None = None
    trajet_estime: bool = False
    score: float = 0.0
    mots_communs: list = field(default_factory=list)   # compétences, outils… communs avec le CV
    manquantes: list = field(default_factory=list)     # demandés par l'offre, absents du CV
    pourquoi: str = ""                                  # explication courte du score
    ia_pertinent: bool | None = None                    # avis de l'IA (offres proches du seuil), None = pas d'avis
    ia_raison: str = ""

    @property
    def cle(self) -> str:
        return f"{self.source}:{self.source_id}"

    def to_dict(self) -> dict:
        return asdict(self)
