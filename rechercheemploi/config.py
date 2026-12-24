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
    "ft_site": False,  # pages publiques de France Travail, sans clé
    "csp_site": True,        # Choisir le service public, sans clé
    "meteojob_site": True,   # Meteojob, sans clé
    "entreprises": ["Lidl", "Monoprix", "Veolia"],  # sites de recrutement lus sans clé (sources/entreprises.py)
    "ouvrir_sites": False,   # ouvre aussi Indeed, HelloWork… dans le navigateur à chaque recherche
    "bot_urls": [],
    "mots_exclus": "",          # mots qui écartent une offre s'ils sont dans son titre
    "seuil_pertinence": 40,     # offres sous ce score masquées (pas supprimées)
    "score_min": 0,             # filtre de la liste (ne change pas le seuil ci-dessus)
    "score_max": 100,
    "ia_reclasser": True,       # avis de l'IA sur les offres proches du seuil, si une clé Anthropic est renseignée
    "ia_appels_max": 2,         # par recherche (10 offres par appel)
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
    "mode_sombre": False,
    "criteres_deplies": False,  # « Plus de critères » ouvert dans l'écran Recherche
    "colonnes_cachees": [],     # colonnes retirées de la liste des offres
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


def resume_criteres(r: dict) -> str:
    """Critères repliés sous « Plus de critères », en une phrase : un filtre actif ne doit jamais passer inaperçu."""
    m = [f"trajet {r['trajet_max_min']} min max ({r['transport'].lower()})" if r.get("trajet_max_min")
         else f"trajet sans limite ({r['transport'].lower()})"]
    unite = r["salaire_unite"].replace(" brut", "")
    if r["salaire_mode"] == "Au moins le SMIC":
        m.append("au moins le SMIC")
    elif r["salaire_mode"] == "Minimum":
        m.append(f"au moins {r['salaire_min']} {unite}")
    elif r["salaire_mode"].startswith("Tranche"):
        m.append(f"de {r['salaire_min']} à {r['salaire_max']} {unite}")
    if r["salaire_mode"] != "Peu importe" and not r["garder_salaire_inconnu"]:
        m.append("salaire indiqué obligatoire")
    exclus = [x.strip() for x in r.get("mots_exclus", "").replace(",", ";").split(";") if x.strip()]
    if exclus:
        m.append("sans «\u00a0" + "\u00a0», «\u00a0".join(exclus[:3]) + "\u00a0»" + ("…" if len(exclus) > 3 else ""))
    texte = " · ".join(m)
    return texte[0].upper() + texte[1:]


def source_configuree(r: dict) -> bool:
    """Au moins une source d'offres est remplie (clé, site public ou pages à surveiller par le bot)."""
    return any(r.get(c) for c in ("ft_client_id", "adzuna_app_id", "ft_site", "csp_site", "meteojob_site", "entreprises",
                                  "bot_urls"))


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
