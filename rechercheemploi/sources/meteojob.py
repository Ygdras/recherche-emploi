"""Meteojob, sans clé : lit la page de résultats publique (« /jobs?what=…&where=… »), que son robots.txt autorise.

La page contient déjà le détail des offres (JSON) : une seule page par mot-clé, aucune fiche à ouvrir.
Mêmes règles que le bot : robots.txt, pause, nombre de pages limité, arrêt au premier refus.
"""
import json
import re
from datetime import date, timedelta
from urllib.parse import urlencode

from .. import geo
from ..models import Offre
from .bot import _CAPTCHA, PAUSE_S, PageIgnoree, SiteArrete, _Navigateur, _sans_balises

SOURCE = "Meteojob"
SITE = "https://www.meteojob.com"
PAGES_MAX = 15
_CONTRATS = {"CDI": "CDI", "CDD": "CDD", "INTERIM": "Intérim", "TEMPORARY": "Intérim", "APPRENTICE": "Alternance",
             "APPRENTICESHIP": "Alternance", "FREELANCE": "Freelance"}
_PAR_AN = {"ANNUM": 1, "YEAR": 1, "MONTH": 12, "HOUR": 1820, "DAY": 260}


def _annonces(x, res: list) -> list:
    """Toutes les annonces du JSON, où qu'elles soient rangées."""
    if isinstance(x, dict):
        if x.get("title") and "publicationDate" in x and "company" in x:
            res.append(x)
        else:
            for y in x.values():
                _annonces(y, res)
    elif isinstance(x, list):
        for y in x:
            _annonces(y, res)
    return res


def _salaire(s: dict) -> tuple[float | None, float | None]:
    bas, haut = s.get("from"), s.get("to")
    if not isinstance(bas, (int, float)) and not isinstance(haut, (int, float)) or s.get("currency", "EUR") != "EUR":
        return None, None
    bas, haut = bas or haut, haut or bas
    facteur = _PAR_AN.get(s.get("period")) or (1 if haut > 10_000 else 12 if haut > 500 else 1820)
    if haut * facteur < 5000:  # « 1 € par heure » : valeur bidon saisie par le recruteur
        return None, None
    return round(bas * facteur), round(haut * facteur)


def lire_page(contenu: str) -> list[Offre]:
    m = re.search(r'<script id="candidate-front-state"[^>]*>(.*?)</script>', contenu, re.S)
    try:
        annonces = _annonces(json.loads(m[1]), []) if m else []
    except ValueError:
        annonces = []
    offres = []
    for a in annonces:
        lieux = [x for x in a.get("locations") or [] if isinstance(x, dict)] or [{}]
        types = a.get("contractTypes") or []
        contrat = next((_CONTRATS[t] for t in types if t in _CONTRATS), "Autre")
        smin, smax = _salaire(a.get("salary") or {})
        texte = ((a.get("labels") or {}).get("salary") or {}).get("value", "") if smin else ""
        ident = str(a.get("id") or "")
        if not re.fullmatch(r"\w+", ident):
            continue
        offres.append(Offre(
            source=SOURCE, source_id=ident, titre=" ".join(str(a["title"]).split()),
            entreprise="" if a.get("anonymous") else (a.get("company") or {}).get("name") or "",
            lieu=lieux[0].get("name") or a.get("locality") or "", lat=lieux[0].get("lat"), lon=lieux[0].get("lon"),
            contrat=contrat, contrat_detail="" if contrat != "Autre" else " ".join(map(str, types)).lower(),
            salaire_texte=texte.replace("\xa0", " "), salaire_min=smin, salaire_max=smax,
            description="\n\n".join(x for x in (_sans_balises(a.get("description")),
                                                _sans_balises(a.get("profileDescription"))) if x),
            url=f"{SITE}/jobs/{ident}", date_publication=str(a["publicationDate"] or "")[:10]))
    return offres


def rechercher(mots_cles: str, depart: dict | None, journal=print, stop=lambda: False, jours_max: int = 30,
               pause: float = PAUSE_S) -> list[Offre]:
    if not depart or not depart.get("insee"):
        journal("⚠ Indiquez votre adresse de départ pour chercher sur Meteojob.")
        return []
    nav = _Navigateur(PAGES_MAX, pause, stop)
    lieu = f"{depart['ville']} ({geo._departement(depart['insee'])})"
    limite = (date.today() - timedelta(days=jours_max)).isoformat()
    offres: dict[str, Offre] = {}
    lues = 0
    for terme in dict.fromkeys(t.strip() for t in mots_cles.split(";") if t.strip()):
        try:
            _, contenu = nav.ouvrir(f"{SITE}/jobs?" + urlencode({"what": terme, "where": lieu}))
        except PageIgnoree as e:
            journal(f"⚠ « {terme} » : {e}.")
            continue
        except SiteArrete as e:
            if not stop():
                journal(f"✖ {e}. Les offres déjà lues sont gardées.")
            break
        trouvees = lire_page(contenu)
        lues += len(trouvees)
        if not trouvees and any(m in contenu.lower() for m in _CAPTCHA):
            journal("✖ le site demande un CAPTCHA, on s'arrête.")
            break
        for o in trouvees:
            if o.date_publication >= limite:
                offres.setdefault(o.cle, o)
    journal(f"{len(offres)} offres ({lues} annonces lues)")
    return list(offres.values())
