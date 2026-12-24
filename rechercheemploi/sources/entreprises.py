"""Sites de recrutement d'entreprises, sans clé : Lidl, Monoprix, Veolia.

Leur robots.txt autorise la lecture des offres, et aucune interdiction n'a été trouvée dans leurs conditions pour un
usage personnel (vérifié en décembre 2026). Le plan du site (sitemap) donne l'adresse de chaque offre, avec son titre et
sa ville : on n'ouvre que les fiches proches de chez l'utilisateur et de sa recherche. Une fiche lue est gardée 15 jours.
Mêmes règles que le bot : robots.txt, pause, nombre de pages limité, arrêt au premier refus.

Écartés après vérification : SNCF, Société Générale et Orange (conditions d'utilisation), Carrefour, BNP Paribas et
Safran (refusent les robots), SmartRecruiters (robots.txt), L'Oréal (conditions illisibles), AP-HP (liste inutilisable).
"""
import html
import re
import threading
from dataclasses import dataclass
from datetime import date, timedelta

import requests

from .. import cache, geo, pertinence
from ..models import Offre
from .bot import (PAUSE_S, PageIgnoree, SiteArrete, _chaine, _contrat, _convertir, _date, _jobpostings, _Navigateur,
                  _normaliser, _Page, _premier)

CACHE_S = 15 * 86400
ANCIENNETE_MAX = 180  # jours : une annonce encore en ligne et mise à jour récemment reste ouverte, sauf au-delà
MARGE_KM = 5  # le centre de la commune peut être hors du rayon, et l'adresse exacte dedans
_VERROU = threading.Lock()  # sites lus en même temps : la liste des communes n'est demandée qu'une fois
_XML = ("xml", "html")
_ADRESSE = re.compile(r"<url>.*?</url>", re.S)
_SEPARATEUR = re.compile(r".*\b(?:h f|f h|fh|hf) ")
_DETAILS = {"PART_TIME": "temps partiel", "FULL_TIME": "temps plein", "INTERN": "stage", "TEMPORARY": "",
            "PERMANENT": "", "OTHER": "", "CONTRACTOR": ""}


@dataclass(frozen=True)
class Site:
    nom: str               # affiché, et source des offres
    plan: str              # adresse du sitemap
    fiche: re.Pattern      # adresse d'une offre : « texte » (titre, puis ville) ou « titre » et « ville », et « id »
    pages: int = 15        # plan et fiches réunis, par recherche


SITES = {s.nom: s for s in (
    Site("Lidl", "https://emplois.lidl.fr/sitemap-jobs.xml",
         re.compile(r"^https://emplois\.lidl\.fr/jobs/(?P<texte>[^/?]+)-(?P<id>\d+)$")),
    Site("Monoprix", "https://recrutement.monoprix.fr/fr/sitemap.xml",
         re.compile(r"^https://recrutement\.monoprix\.fr/fr/annonce/(?P<id>\d+)-(?P<texte>[^/?]+)$"),
         pages=10),  # le site demande 10 s entre deux pages
    Site("Veolia", "https://jobs.veolia.com/fr/sitemap.xml",
         re.compile(r"^https://jobs\.veolia\.com/fr/emploi/(?P<ville>[^/?]+)/(?P<titre>[^/?]+)/\d+/(?P<id>\d+)$")),
)}


# ------------------------------------------------------------------ villes
def _ville(nom: str) -> str:
    """« St-Ouen cedex », « Paris 15 » -> forme commune aux adresses des sites et à la liste officielle."""
    t = re.sub(r" cedex( \d+)?$", "", _normaliser(nom))
    t = re.sub(r"^(paris|lyon|marseille) \d+(er?|eme)?$", r"\1", t)
    return re.sub(r"\bste\b", "sainte", re.sub(r"\bst\b", "saint", t))


def _villes_autour(depart: dict, rayon_km: float) -> dict[str, dict]:
    """{nom normalisé: commune la plus proche portant ce nom} ; tout le département si aucun rayon n'est réglé."""
    res: dict[str, dict] = {}
    for dep in geo.departements_autour(depart, rayon_km):
        for c in geo.communes(dep):
            km = geo.distance_km(depart["lat"], depart["lon"], c["lat"], c["lon"])
            nom = _ville(c["nom"])
            if (not rayon_km or km <= rayon_km + MARGE_KM) and (nom not in res or km < res[nom]["km"]):
                res[nom] = {**c, "departement": dep, "km": km}
    return res


def _dep_postal(cp: str) -> str:
    return cp[:3] if cp.startswith(("97", "98")) else cp[:2]


def _meme_departement(cp: str, departement: str) -> bool:
    return _dep_postal(cp) == ("20" if departement in ("2A", "2B") else departement)


def _titre_et_ville(m: re.Match, villes: dict[str, dict]) -> tuple[str, dict] | None:
    """Titre et commune lus dans l'adresse de l'offre, ou None si ce n'est pas près de chez l'utilisateur."""
    g = m.groupdict()
    if g.get("ville"):
        commune = villes.get(_ville(g["ville"]))
        return (_normaliser(g["titre"]), commune) if commune else None
    texte = _normaliser(g["texte"])
    if postal := re.search(r"^(.*) (\d{5}) (.+)$", texte):
        commune = villes.get(_ville(postal[3]))
        return (postal[1], commune) if commune and _meme_departement(postal[2], commune["departement"]) else None
    if avant := _SEPARATEUR.match(texte):  # « … h f colmar »
        commune = villes.get(_ville(texte[avant.end():]))
        return (texte[:avant.end()].strip(), commune) if commune else None
    mots = texte.split()
    for i in range(1, len(mots)):  # le nom le plus long d'abord : « saint ouen sur seine » avant « seine »
        if commune := villes.get(_ville(" ".join(mots[i:]))):
            return " ".join(mots[:i]), commune
    return None


# ------------------------------------------------------------------ lecture
def lire_plan(contenu: str, site: Site) -> list[tuple[str, re.Match, str]]:
    """[(adresse, adresse découpée, date de mise à jour)] des offres du plan du site."""
    res = []
    for bloc in _ADRESSE.findall(contenu):
        loc = re.search(r"<loc>\s*(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?\s*</loc>", bloc, re.S)
        url = html.unescape(loc[1]) if loc else ""
        if m := site.fiche.match(url):
            maj = re.search(r"<lastmod>\s*([^<]+)", bloc)
            res.append((url, m, _date(maj[1]) if maj else ""))
    return res


def lire_fiche(contenu: str, url: str, ident: str, site: Site, commune: dict) -> Offre | None:
    """None si la fiche est illisible, expirée, ou dans une autre commune du même nom."""
    jobs = _jobpostings(_Page(contenu).blocs)
    trouve = _convertir(jobs[0], url) if jobs else None
    if not trouve or not trouve[1]:
        return None
    job, o = jobs[0], trouve[0]
    fin = _date(job.get("validThrough"))
    if fin and fin < date.today().isoformat():
        return None
    endroit = _premier(job.get("jobLocation"))
    adresse = _premier(endroit.get("address")) if isinstance(endroit, dict) else None
    adresse = adresse if isinstance(adresse, dict) else {}
    cp, ville = _chaine(adresse.get("postalCode")), _chaine(adresse.get("addressLocality")) or commune["nom"]
    region = _normaliser(_chaine(adresse.get("addressRegion")))
    if re.fullmatch(r"\d{5}", cp):
        if not _meme_departement(cp, commune["departement"]):
            return None
        o.lieu = " ".join(f"{_chaine(adresse.get('streetAddress'))} {cp} {ville}".split())
    else:
        if region and commune.get("region") and region != _normaliser(commune["region"]):
            return None
        o.lieu = f"{commune['departement']} - {ville}"
    o.source, o.source_id, o.entreprise, o.url = site.nom, ident, site.nom, url
    types = job.get("employmentType")
    types = [_chaine(t) for t in (types if isinstance(types, list) else [types])]
    page = re.search(r"<title[^>]*>(.*?)</title>", contenu, re.S | re.I)  # Monoprix y écrit « CDD, 1 mois »
    if o.contrat == "Autre" or "TEMPORARY" in types:
        o.contrat = _contrat(" ".join(types), html.unescape(page[1]) if page else o.titre, o.description)
    o.contrat_detail = ", ".join(x for x in (_DETAILS.get(t, "" if t.upper() == o.contrat.upper() else t.lower())
                                             for t in types) if x)
    return o


def _situer(o: Offre, commune: dict) -> None:
    """Coordonnées de l'annonce, sinon de son adresse, sinon le centre de la commune."""
    if o.lat is not None:
        return
    if re.search(r"\d.*\d{5}", o.lieu):
        try:
            g = geo.geocoder(o.lieu)
        except (requests.RequestException, ValueError, KeyError):
            g = None
        if g and geo._departement(g["insee"]) == commune["departement"]:
            o.lat, o.lon = g["lat"], g["lon"]
            return
    o.lat, o.lon = commune["lat"], commune["lon"]


def rechercher(nom: str, mots_cles: str, depart: dict | None, rayon_km: int = 30, journal=print, stop=lambda: False,
               jours_max: int = 30, pause: float = PAUSE_S) -> list[Offre]:
    site = SITES[nom]
    if not depart or not depart.get("insee"):
        journal("⚠ Indiquez votre adresse de départ : seules les offres proches de chez vous sont lues.")
        return []
    with _VERROU:
        villes = _villes_autour(depart, rayon_km)
    if not villes:
        journal("⚠ La liste officielle des communes ne répond pas : réessayez plus tard.")
        return []
    nav = _Navigateur(site.pages, pause, stop)
    limite = (date.today() - timedelta(days=jours_max)).isoformat()
    trop_vieille = (date.today() - timedelta(days=ANCIENNETE_MAX)).isoformat()
    offres: list[Offre] = []
    proches: list[tuple[Offre, str, str, dict]] = []
    annonces, reprises = [], 0
    try:
        annonces = lire_plan(nav.ouvrir(site.plan, _XML)[1], site)
        if not annonces:
            journal("⚠ aucune offre lisible : le site a peut-être changé.")
        for url, m, maj in annonces:
            trouve = _titre_et_ville(m, villes)
            if trouve and (not maj or maj >= limite):
                proches.append((Offre(site.nom, m["id"], trouve[0]), url, m["id"], trouve[1]))
        # les titres les plus proches de la recherche d'abord, puis les plus près ; sans rapport : fiche pas ouverte
        pertinence.evaluer(pertinence.profil("", mots_cles), [p[0] for p in proches])
        for essai, url, ident, commune in sorted(proches, key=lambda p: (-p[0].score, p[3]["km"])):
            if essai.score <= 0 or stop():
                break
            donnees = cache.lire(f"entreprise|{url}", CACHE_S)
            if donnees:
                reprises += 1
                if "titre" not in donnees:
                    continue  # déjà vue : expirée, ou dans une autre commune du même nom
                o = Offre(**donnees)
            elif nav.restantes <= 0:
                continue  # plus de page à ouvrir, mais les fiches déjà connues restent utilisables
            else:
                try:
                    o = lire_fiche(nav.ouvrir(url)[1], url, ident, site, commune)
                except PageIgnoree:
                    continue
                if not o:
                    cache.ecrire(f"entreprise|{url}", {"ecartee": True})
                    continue
                _situer(o, commune)
                cache.ecrire(f"entreprise|{url}", o.to_dict())
            if not o.date_publication or o.date_publication >= trop_vieille:
                offres.append(o)
    except (SiteArrete, PageIgnoree) as e:
        if not stop():
            journal(f"✖ {e}. Les offres déjà lues sont gardées.")
    journal(f"{len(offres)} offres ({len(annonces)} annonces en ligne, {len(proches)} récentes près de chez vous, "
            f"{site.pages - nav.restantes} pages ouvertes, {reprises} fiches déjà lues)")
    return offres
