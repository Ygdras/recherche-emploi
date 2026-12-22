"""Choisir le service public (choisirleservicepublic.gouv.fr), sans clé : mairies, hôpitaux, État.

Son robots.txt ouvre la recherche et les fiches. On lit la liste « mot-clé + département », puis les fiches les plus
proches de la recherche. Une fiche lue est gardée 15 jours : chaque recherche ouvre donc surtout de nouvelles offres.
Mêmes règles que le bot : robots.txt, pause, nombre de pages limité, arrêt au premier refus.
"""
import html
import re
from datetime import date, timedelta
from urllib.parse import quote

import requests

from .. import cache, geo, pertinence
from ..models import Offre
from .bot import (_CAPTCHA, PAUSE_S, PageIgnoree, SiteArrete, _contrat, _jobpostings, _Navigateur, _Page, _chaine,
                  _normaliser, _sans_balises)

SOURCE = "Service public"
SITE = "https://choisirleservicepublic.gouv.fr"
PAGES_MAX = 15        # listes et fiches réunies, par recherche
LISTES_MAX = 6
CACHE_S = 15 * 86400
_MOIS = ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre", "novembre",
         "decembre")
# département -> numéro du filtre « localisation » du site
_LIEUX = dict(p.split(":") for p in (
    "01:330 02:317 03:243 04:324 05:327 06:325 07:331 08:264 09:302 10:265 11:290 12:303 13:326 14:247 15:244 16:320 "
    "17:321 18:258 19:295 2A:268 2B:269 21:250 22:254 23:296 24:238 25:277 26:332 27:280 28:259 29:255 30:291 31:305 "
    "32:304 33:239 34:292 35:256 36:260 37:261 38:334 39:279 40:240 41:262 42:335 43:245 44:312 45:263 46:307 47:241 "
    "48:293 49:313 50:248 51:267 52:266 53:314 54:298 55:299 56:257 57:300 58:251 59:310 60:318 61:249 62:311 63:246 "
    "64:242 65:306 66:294 67:236 68:237 69:336 70:278 71:252 72:315 73:337 74:333 75:284 76:281 77:285 78:289 79:322 "
    "80:319 81:308 82:309 83:328 84:329 85:316 86:323 87:297 88:301 89:253 90:276 91:282 92:283 93:286 94:287 95:288 "
    "971:270 972:272 973:271 974:274 976:273").split())


def _date(texte: str) -> str:
    """« 21 décembre 2026 » ou « 21/12/2026 » -> 2026-12-21 ; vide si le texte n'est pas compris."""
    t = _normaliser(texte)
    if m := re.search(r"(\d{1,2}) (\d{1,2}) (\d{4})", t):
        jour, mois, an = map(int, m.groups())
    elif (m := re.search(r"(\d{1,2})(?:er)? ([a-z]+) (\d{4})", t)) and m[2] in _MOIS:
        jour, mois, an = int(m[1]), _MOIS.index(m[2]) + 1, int(m[3])
    else:
        return ""
    try:
        return date(an, mois, jour).isoformat()
    except ValueError:
        return ""


def lire_liste(contenu: str) -> list[dict]:
    """[{url, titre, date}] d'une page de résultats."""
    res = []
    for bloc in contenu.split("fr-card--offer")[1:]:
        m = re.search(r'href="(' + re.escape(SITE) + r'/offre-emploi/[^"]+)"[^>]*>(.*?)</a>', bloc, re.S)
        if m:
            depuis = re.search(r"En ligne depuis le ([^<]+)", bloc)
            res.append({"url": html.unescape(m[1]), "titre": " ".join(_sans_balises(m[2]).split()),
                        "date": _date(depuis[1]) if depuis else ""})
    return res


def _champ(texte: str, nom: str) -> str:
    """Valeur écrite sous un intitulé de la fiche (« Localisation : » puis « Dole »)."""
    m = re.search(rf"^{nom}\s*:?\s*\n+([^\n]+)", texte, re.M | re.I)
    return "" if not m or _normaliser(m[1]).startswith("non renseign") else m[1].strip()


def lire_fiche(contenu: str, url: str, departement: str) -> Offre | None:
    jobs = _jobpostings(_Page(contenu).blocs)
    if not jobs:
        return None
    job = {k[:1].lower() + k[1:]: v for k, v in jobs[0].items()}
    titre = _chaine(job.get("title"))
    if not titre:
        return None
    texte = _sans_balises(re.sub(r"<(script|style|svg)\b.*?</\1>", " ", contenu, flags=re.S | re.I))
    description = _sans_balises(job.get("description"))
    profil = re.search(r"^Profil recherché\s*\n(.*?)(?=^Qui sommes-nous|^À propos|\Z)", texte, re.S | re.M)
    if profil:
        description += "\n\nProfil recherché\n" + profil[1].strip()[:3000]
    nature, duree = _champ(texte, "Nature de l.emploi"), _champ(texte, "Durée du contrat")
    contrat = _contrat("", titre, description)
    if duree:
        contrat = "CDD"
    elif contrat == "Autre":
        contrat = "CDI"  # poste permanent : le détail ci-dessous dit pour qui il est ouvert
    ville = re.sub(r"\s*\(\w{2,3}\)\s*,\s*France$", "", _champ(texte, "Localisation"))
    ref = re.search(r"-reference-([^/]+)/?$", url)
    return Offre(
        source=SOURCE, source_id=ref[1] if ref else url.rstrip("/").rsplit("/", 1)[-1], titre=titre,
        entreprise=_chaine(job.get("hiringOrganization")), lieu=f"{departement} - {ville}" if ville else departement,
        contrat=contrat, contrat_detail=" ".join(x for x in (duree, nature and f"({nature[:1].lower()}{nature[1:]})") if x),
        description=description, url=url, date_publication=_date(_chaine(job.get("datePosted"))))


def _situer(o: Offre, departement: str) -> None:
    """« Dole » -> centre de la commune ; « 10 rue de la Sorbonne 75005 Paris » -> cette adresse, si elle est bien là."""
    lieu = o.lieu.partition(" - ")[2]
    try:
        if re.search(r"\d", lieu):
            g = geo.geocoder(lieu)
            if g and geo._departement(g["insee"]) != departement:
                g = None
        else:
            g = geo.commune(re.sub(r"\s*\(.*", "", lieu).strip(), departement) if lieu else None
    except (requests.RequestException, ValueError, KeyError):
        return
    if g:
        o.lat, o.lon = g["lat"], g["lon"]


def rechercher(mots_cles: str, depart: dict | None, rayon_km: int = 30, journal=print, stop=lambda: False,
               jours_max: int = 30, pause: float = PAUSE_S) -> list[Offre]:
    if not depart or not depart.get("insee"):
        journal("⚠ Indiquez votre adresse de départ : la recherche se fait par département.")
        return []
    termes = list(dict.fromkeys(t.strip() for t in mots_cles.split(";") if t.strip()))
    departements = [d for d in geo.departements_autour(depart, rayon_km) if d in _LIEUX]
    nav = _Navigateur(PAGES_MAX, pause, stop)
    limite = (date.today() - timedelta(days=jours_max)).isoformat()
    vues: dict[str, tuple[dict, str]] = {}
    offres: list[Offre] = []
    reprises = 0
    try:
        for dep, terme in [(d, t) for d in departements for t in termes][:LISTES_MAX]:
            url = f"{SITE}/nos-offres/filtres/mot-cles/{quote(terme, safe='')}/localisation/{_LIEUX[dep]}/"
            try:
                contenu = nav.ouvrir(url)[1]
            except PageIgnoree as e:
                journal(f"⚠ « {terme} » ({dep}) : {e}.")
                continue
            annonces = lire_liste(contenu)
            if not annonces and any(m in contenu.lower() for m in _CAPTCHA):
                raise SiteArrete("le site demande un CAPTCHA")
            for a in annonces:
                if not a["date"] or a["date"] >= limite:
                    vues.setdefault(a["url"], (a, dep))
        # les titres les plus proches de la recherche d'abord ; sans rapport : on n'ouvre pas la fiche
        essais = [(Offre(source=SOURCE, source_id=u, titre=a["titre"]), u, dep) for u, (a, dep) in vues.items()]
        pertinence.evaluer(pertinence.profil("", mots_cles), [e[0] for e in essais])
        for essai, url, dep in sorted(essais, key=lambda e: -e[0].score):
            if essai.score <= 0 or stop():
                break
            donnees = cache.lire(f"csp|{url}", CACHE_S)
            if donnees:
                offres.append(Offre(**donnees))
                reprises += 1
                continue
            if nav.restantes <= 0:
                continue  # plus de page à ouvrir, mais les fiches déjà connues restent utilisables
            try:
                o = lire_fiche(nav.ouvrir(url)[1], url, dep)
            except PageIgnoree:
                continue
            if o:
                _situer(o, dep)
                cache.ecrire(f"csp|{url}", o.to_dict())
                offres.append(o)
    except SiteArrete as e:
        if not stop():
            journal(f"✖ {e}. Les offres déjà lues sont gardées.")
    journal(f"{len(offres)} offres ({len(vues)} annonces vues, {PAGES_MAX - nav.restantes} pages ouvertes, "
            f"{reprises} fiches déjà lues)")
    return offres
