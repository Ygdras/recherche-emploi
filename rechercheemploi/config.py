"""Réglages de l'utilisateur, enregistrés dans Documents/RechercheEmploi/reglages.json."""
import json
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("RECHERCHE_EMPLOI_DIR") or (Path.home() / "Documents" / "RechercheEmploi"))
SETTINGS_FILE = DATA_DIR / "reglages.json"
DB_FILE = DATA_DIR / "offres.sqlite"

TRANSPORTS = ["Voiture", "Transports en commun", "Vélo", "À pied"]
CONTRATS = ["CDI", "CDD", "Intérim", "Alternance", "Freelance", "Autre"]
MODES_SALAIRE = ["Peu importe", "Au moins le SMIC", "Minimum", "Tranche (min - max)"]
UNITES_SALAIRE = ["€ brut / mois", "€ brut / an"]
SMIC_MENSUEL_BRUT = 1867.02  # au 1er juin 2026 (35 h) - modifiable dans Paramètres

DEFAULT_LETTER = """Madame, Monsieur,

Votre offre pour le poste de {poste} au sein de {entreprise} a retenu toute mon attention.

Mon parcours m'a permis de développer des compétences en {competences}, que je souhaite aujourd'hui mettre au service de votre équipe{ville_phrase}.

Ma rigueur, ma motivation et mon esprit d'équipe me permettront de contribuer rapidement à vos projets. Vous trouverez mon CV en pièce jointe.

Je me tiens à votre disposition pour un entretien à votre convenance.

Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées.

{nom}
{telephone}
"""

DEFAULTS = {
    "nom": "",
    "telephone": "",
    "adresse": "",
    "transport": "Voiture",
    "cv_path": "",
    "mots_cles": "",
    "rayon_km": 30,
    "salaire_mode": "Peu importe",
    "salaire_unite": "€ brut / mois",
    "salaire_min": 0,
    "salaire_max": 0,
    "smic_mensuel_brut": SMIC_MENSUEL_BRUT,
    "trajet_max_min": 60,
    "contrats": ["CDI", "CDD"],
    "garder_salaire_inconnu": True,
    "ft_client_id": "",
    "ft_client_secret": "",
    "adzuna_app_id": "",
    "adzuna_app_key": "",
    "navitia_key": "",
    "smtp_server": "smtp.gmail.com",
    "smtp_port": 587,
    "smtp_email": "",
    "smtp_password": "",
    "competences": "votre domaine",
    "objet_mail": "Candidature : {poste}",
    "lettre_modele": DEFAULT_LETTER,
    "relance_jours": 7,
    "auto_heure": "08:00",
    "anthropic_api_key": "",
}


PROFIL_INITIAL = Path(__file__).with_name("profil_initial.json")


def load() -> dict:
    data = dict(DEFAULTS)
    if not SETTINGS_FILE.exists() and PROFIL_INITIAL.exists():  # premier lancement
        try:
            data.update(json.loads(PROFIL_INITIAL.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    if SETTINGS_FILE.exists():
        try:
            data.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return data


def save(settings: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


def fourchette_annuelle(r: dict) -> tuple[float, float]:
    """Traduit le réglage de salaire en (minimum, maximum) brut annuel ; 0 = pas de limite."""
    mode = r.get("salaire_mode", "Peu importe")
    if mode == "Au moins le SMIC":
        return float(r.get("smic_mensuel_brut") or SMIC_MENSUEL_BRUT) * 12, 0.0
    if mode not in ("Minimum", "Tranche (min - max)"):
        return 0.0, 0.0
    f = 12 if r.get("salaire_unite", "").endswith("mois") else 1
    smin = float(r.get("salaire_min") or 0) * f
    smax = float(r.get("salaire_max") or 0) * f if mode.startswith("Tranche") else 0.0
    return smin, smax
