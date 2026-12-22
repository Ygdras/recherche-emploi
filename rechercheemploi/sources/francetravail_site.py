"""France Travail (site public), sans clé API : lit les pages métier que le site propose lui-même aux robots.

Le robots.txt du site interdit la recherche par mots-clés (« motsCles= ») et le bouton « Afficher plus » (« t:ac= »).
On passe donc par les pages « métier + département » de ses sitemaps, soit 20 offres au plus par page.
La fiche complète est remplie en JavaScript : on garde l'extrait affiché dans la liste, sans salaire ni contact.

Chaque adresse est vérifiée dans robots.txt, une seule requête part toutes les 3 secondes, et au moindre refus
(401, 403, 429, CAPTCHA) on s'arrête. Ne rien ajouter ici qui contourne un refus.
"""
import json
import re
import sqlite3
import time
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests

from .. import __version__, config, geo
from ..models import Offre
from .bot import _CAPTCHA, REFUS, PageIgnoree, Robots, SiteArrete, _normaliser, _texte

SOURCE = "France Travail (site)"
SITE = "https://candidat.francetravail.fr"
SITEMAP = SITE + "/rechercheoffre/sitemap/croisements-metiers-departements.xml"
USER_AGENT = f"RechercheEmploi/{__version__} (usage personnel)"
PAUSE_S = 3.0
PAUSE_MAX_S = 30.0     # si robots.txt demande plus, on renonce
PAGES_MAX = 15         # pages métier ouvertes par recherche
OFFRES_MAX = 200       # offres gardées par recherche
CACHE_PAGE_S = 6 * 3600          # une page métier lue il y a moins de 6 h n'est pas redemandée
CACHE_SITEMAP_S = 7 * 24 * 3600

_PAGE_METIER = re.compile(re.escape(SITE) + r"/offres/emploi/([^/?#]+)/([^/?#]+)/s\d+m\d+d(\w+)")
_PERIMEE = ("offre n'est plus disponible", "offre n’est plus disponible", "offre n'existe plus", "offre a expiré")
_MOTS_VIDES = {"des", "les", "pour", "aux", "une", "sur", "dans", "avec"}
# Métiers courants sans page à leur nom -> page la plus proche (mots simplifiés par _racines)
_PROCHES = [
    ("accueil", ["receptionniste"]),
    ("standardiste", ["receptionniste"]),
    ("assistant administratif", ["adjoint-administratif", "secretaire-administratif", "assistant-de-gestion"]),
    ("agent administratif", ["adjoint-administratif", "secretaire-administratif"]),
    ("employe administratif", ["adjoint-administratif", "secretaire-administratif"]),
    ("back office", ["assistant-de-gestion", "adjoint-administratif"]),
    ("assistant direction", ["secretaire", "assistant-de-gestion"]),
    ("magasinier", ["preparateur-de-commande", "manutentionnaire"]),
    ("cariste", ["manutentionnaire", "preparateur-de-commande"]),
    ("livreur", ["chauffeur-livreur"]),
    ("vigile", ["agent-de-securite"]),
]


# ------------------------------------------------------------------ cache
class _Cache:
    """Pages déjà lues (SQLite), pour ne pas les redemander au site."""

    def __init__(self):
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(config.DATA_DIR / "cache_francetravail.sqlite"))
        self.db.execute("CREATE TABLE IF NOT EXISTS pages (url TEXT PRIMARY KEY, lue_le REAL, contenu TEXT)")
        self.db.execute("DELETE FROM pages WHERE url<>? AND lue_le<?", (SITEMAP, time.time() - CACHE_PAGE_S))
        self.db.commit()

    def lire(self, url: str, age_max: float) -> list | None:
        r = self.db.execute("SELECT contenu FROM pages WHERE url=? AND lue_le>?", (url, time.time() - age_max)).fetchone()
        return json.loads(r[0]) if r else None

    def ecrire(self, url: str, contenu: list) -> None:
        self.db.execute("REPLACE INTO pages VALUES (?,?,?)", (url, time.time(), json.dumps(contenu, ensure_ascii=False)))
        self.db.commit()

    def fermer(self) -> None:
        self.db.close()


# ------------------------------------------------------------------ navigation
class Site:
    """Ouvre les pages du site en respectant robots.txt et la pause entre deux requêtes."""

    def __init__(self, stop=lambda: False, pause: float = PAUSE_S):
        self.stop = stop
        self.pause = pause
        self.pages = 0
        self._dernier = float("-inf")
        self._regles: tuple[RobotFileParser, Robots] | None = None

    def _get(self, url: str) -> requests.Response:
        while (reste := self._dernier + self.pause - time.monotonic()) > 0 and not self.stop():
            time.sleep(min(reste, 0.5))  # par petits bouts : l'arrêt demandé reste rapide
        if self.stop():
            raise SiteArrete("recherche arrêtée")
        try:
            r = requests.get(url, timeout=60, allow_redirects=False,
                             headers={"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9"})
        except requests.RequestException as e:
            raise SiteArrete("site injoignable, vérifiez votre connexion Internet") from e
        finally:
            self._dernier = time.monotonic()
        if r.status_code in REFUS:
            raise SiteArrete("trop de demandes, réessayez dans quelques heures (erreur 429)" if r.status_code == 429
                             else f"le site refuse les robots (erreur {r.status_code})")
        return r

    def autorise(self, url: str) -> bool:
        """Double contrôle : urllib.robotparser ignore les jokers « * » (il ouvrirait « motsCles= »), Robots les lit."""
        if self._regles is None:
            r = self._get(SITE + "/robots.txt")
            if r.status_code != 200:
                raise SiteArrete(f"robots.txt illisible (erreur {r.status_code}), par prudence on n'insiste pas")
            texte = _texte(r)
            if "user-agent" not in texte.lower():  # page d'erreur ou de contrôle à la place des règles
                raise SiteArrete("robots.txt illisible, par prudence on n'insiste pas")
            standard = RobotFileParser()
            # sans les lignes vides : robotparser oublierait toutes les règles (une ligne vide suit « User-agent »)
            standard.parse([ligne for ligne in texte.splitlines() if ligne.strip()])
            robots = Robots(texte)
            if robots.pause > PAUSE_MAX_S:
                raise SiteArrete(f"le site demande {robots.pause:.0f} s entre deux pages, c'est trop long")
            self.pause = max(self.pause, robots.pause)
            self._regles = standard, robots
        standard, robots = self._regles
        return standard.can_fetch(USER_AGENT, url) and robots.autorise(url)

    def ouvrir(self, url: str) -> str:
        for _ in range(3):
            if urlsplit(url).netloc != urlsplit(SITE).netloc or urlsplit(url).scheme != "https":
                raise PageIgnoree("page déplacée vers un autre site")
            if not self.autorise(url):
                raise PageIgnoree("page interdite aux robots (robots.txt)")
            self.pages += 1
            r = self._get(url)
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("Location"):
                url = urljoin(url, r.headers["Location"])  # la nouvelle adresse est vérifiée à son tour
                continue
            if r.status_code != 200:
                raise PageIgnoree(f"erreur {r.status_code}")
            texte = _texte(r)
            debut = texte[:20_000].lower()
            if "data-id-offre" not in texte and ("captcha" in debut or any(m in debut for m in _CAPTCHA)):
                raise SiteArrete("le site demande un CAPTCHA")
            return texte
        raise PageIgnoree("trop de redirections")

    def existe(self, url: str) -> bool | None:
        """L'offre est-elle toujours en ligne ? None si on ne peut pas conclure. SiteArrete si le site refuse."""
        try:
            texte = self.ouvrir(url).lower()
        except PageIgnoree as e:
            return False if str(e) in ("erreur 404", "erreur 410") else None
        if any(m in texte for m in _PERIMEE):
            return False
        return True if url.rsplit("/", 1)[-1].lower() in texte else None  # renvoyé vers une page générale ?


# ------------------------------------------------------------------ mots-clés -> pages métier
def _racines(texte: str) -> list[str]:
    """Mots sans accent, au masculin singulier approché : « Assistantes administratives » -> assistant administratif."""
    res = []
    for m in _normaliser(texte).split():
        if len(m) < 3 or m in _MOTS_VIDES:
            continue
        m = m.rstrip("sx") if len(m) > 4 else m
        for fin, remplace in (("trice", "teur"), ("euse", "eur"), ("ienne", "ien"), ("ive", "if"), ("e", "")):
            if m.endswith(fin) and len(m) > len(fin) + 2:
                m = m[:-len(fin)] + remplace
                break
        res.append(m)
    return res


def metiers_pour(terme: str, metiers) -> list[str]:
    """Pages métier qui correspondent à une expression, la plus proche d'abord."""
    voulu = _racines(terme)
    if not voulu:
        return []
    trouves = []
    for metier in metiers:
        mots = _racines(metier)
        if not mots:
            continue
        # « secrétaire » -> secretaire-medical ; « comptable fournisseurs » -> comptable. Mais « assistant commercial »
        # n'est pas un commercial : le nom principal (premier mot) doit être le même.
        if set(voulu) <= set(mots) or (mots[0] == voulu[0] and set(mots) <= set(voulu)):
            trouves.append((mots != voulu, len(mots), metier))
    if trouves:
        return [m for *_, m in sorted(trouves)]
    for cle, proches in _PROCHES:
        if set(_racines(cle)) <= set(voulu):
            return [m for m in proches if m in metiers]
    return []


# ------------------------------------------------------------------ lecture d'une page métier
class _Liste(HTMLParser):
    """Offres (dictionnaires de textes bruts) d'une page de résultats."""

    def __init__(self, contenu: str):
        super().__init__()
        self.offres: list[dict] = []
        self._o = None
        self._champ = None
        self._parent = None
        self.feed(contenu)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag == "li" and a.get("data-id-offre"):
            self._o = {"id": a["data-id-offre"]}
            self.offres.append(self._o)
            self._champ = None
        elif self._o is None:
            return
        elif tag == "span" and "media-heading-title" in classes:
            self._champ, self._parent = "titre", None
        elif tag == "p":
            self._champ = next((c for c in ("subtext", "description", "contrat", "date") if c in classes), None)
            if "visible-xs" in classes:  # répétition du contrat pour les téléphones
                self._champ = None
        elif tag == "span" and self._champ in ("subtext", "contrat"):
            self._parent, self._champ = self._champ, {"subtext": "lieu", "contrat": "duree"}[self._champ]
        elif tag == "br" and self._champ:
            self.handle_data("\n")

    def handle_data(self, data):
        if self._o is not None and self._champ:
            self._o[self._champ] = self._o.get(self._champ, "") + data

    def handle_endtag(self, tag):
        if tag == "span" and self._champ in ("titre", "lieu", "duree"):
            self._champ, self._parent = self._parent, None
        elif tag == "p":
            self._champ = self._parent = None
        elif tag == "ul":
            self._o = self._champ = None


def _contrat(texte: str) -> str:
    t = _normaliser(texte)
    for nom, rx in (("Alternance", r"alternance|apprenti|professionnalisation"), ("Intérim", r"interim"),
                    ("CDI", r"\bcdi\b|indeterminee"), ("CDD", r"\bcdd\b|determinee|saisonnier"),
                    ("Freelance", r"liberal|independant|franchise|freelance")):
        if re.search(rx, t):
            return nom
    return "Autre"


def _date(texte: str, aujourdhui: date) -> str:
    """« Publié il y a 9 jours » -> date AAAA-MM-JJ ; vide si le texte n'est pas compris."""
    t = _normaliser(texte)
    if "aujourd hui" in t:
        jours = 0
    elif "hier" in t.split():
        jours = 1
    elif m := re.search(r"(plus de )?(\d+) jour", t):
        jours = int(m[2]) + bool(m[1])
    else:
        return ""
    return (aujourdhui - timedelta(days=jours)).isoformat()


def lire_page(contenu: str, aujourdhui: date | None = None) -> list[Offre]:
    offres = []
    for d in _Liste(contenu).offres:
        ident, titre = d["id"], " ".join(d.get("titre", "").split())
        if not titre or not re.fullmatch(r"\w+", ident):
            continue
        duree = " ".join(d.get("duree", "").split())
        contrat = " ".join(d.get("contrat", "").split())
        nom = _contrat(contrat)
        lignes = (" ".join(ligne.split()) for ligne in d.get("description", "").splitlines())
        offres.append(Offre(
            source=SOURCE, source_id=ident, titre=titre,
            entreprise=" ".join(d.get("subtext", "").split()).strip("- "),
            lieu=" ".join(d.get("lieu", "").split()), contrat=nom,
            contrat_detail=" ".join(x for x in (contrat if nom == "Autre" else "",
                                                "" if duree.lower().startswith("non rens") else duree) if x),
            description="\n".join(ligne for ligne in lignes if ligne),
            url=f"{SITE}/offres/recherche/detail/{ident}",
            date_publication=_date(d.get("date", ""), aujourdhui or date.today())))
    return offres


# ------------------------------------------------------------------ recherche
def _pages_metier(site: Site, cache: _Cache, journal) -> dict[tuple[str, str], str]:
    """{(métier, département): adresse} d'après le sitemap du site (relu une fois par semaine)."""
    adresses = cache.lire(SITEMAP, CACHE_SITEMAP_S)
    if not adresses:
        journal("  Lecture de la liste des métiers du site (une fois par semaine)…")
        try:
            adresses = [u for u in re.findall(r"<loc>\s*(.*?)\s*</loc>", site.ouvrir(SITEMAP))
                        if _PAGE_METIER.fullmatch(u)]
        except PageIgnoree as e:
            raise SiteArrete(f"liste des métiers indisponible ({e})") from e
        if not adresses:
            raise SiteArrete("la liste des métiers du site a changé, elle n'est plus lisible")
        cache.ecrire(SITEMAP, adresses)
    res = {}
    for u in adresses:
        metier, _, dep = _PAGE_METIER.fullmatch(u).groups()
        res.setdefault((metier, dep.zfill(2)), u)
    return res


def _situer(o: Offre, nom_departement: str) -> None:
    """« 93 - Les Lilas » -> coordonnées de la commune (rien si seul le département est indiqué)."""
    m = re.fullmatch(r"(\w{2,3}) - (.+)", o.lieu)
    if not m or _normaliser(m[2]) == _normaliser(nom_departement):
        return
    try:
        g = geo.commune(m[2], m[1])
    except (requests.RequestException, ValueError, KeyError):
        return
    if g:
        o.lat, o.lon = g["lat"], g["lon"]


def rechercher(mots_cles: str, depart: dict | None, rayon_km: int = 30, journal=print, stop=lambda: False,
               jours_max: int = 30, pages_max: int = PAGES_MAX, offres_max: int = OFFRES_MAX,
               pause: float = PAUSE_S) -> list[Offre]:
    """`mots_cles` : expressions séparées par « ; ». `depart` : résultat de geo.geocoder."""
    journal("France Travail (site public)…")
    if not depart or not depart.get("insee"):
        journal("  ⚠ Indiquez votre adresse de départ : les pages du site sont classées par département.")
        return []
    site, cache = Site(stop, pause), _Cache()
    offres: dict[str, Offre] = {}
    limite = (date.today() - timedelta(days=jours_max)).isoformat()
    lues = reprises = illisibles = vieilles = laissees = 0
    try:
        pages = _pages_metier(site, cache, journal)
        metiers = {m for m, _ in pages}
        par_terme = []
        for terme in [t.strip() for t in mots_cles.split(";") if t.strip()]:
            trouves = metiers_pour(terme, metiers)
            if trouves:
                journal(f"  « {terme} » → {', '.join(m.strip('-').replace('-', ' ') for m in trouves)}")
                par_terme.append(trouves)
            else:
                journal(f"  « {terme} » : pas de page métier sur France Travail.")
        if not par_terme:
            return []
        # mon département d'abord, puis les voisins ; pour chacun, le métier le plus proche de chaque mot-clé d'abord
        ordre = [m for rang in range(max(map(len, par_terme))) for t in par_terme if rang < len(t) for m in [t[rang]]]
        a_lire = dict.fromkeys(pages[m, d] for d in geo.departements_autour(depart, rayon_km)
                               for m in ordre if (m, d) in pages)
        for url in a_lire:
            if stop() or len(offres) >= offres_max:
                break
            donnees = cache.lire(url, CACHE_PAGE_S)
            if donnees is not None:
                trouvees = [Offre(**d) for d in donnees]
                reprises += 1
            elif lues >= pages_max:
                laissees += 1
                continue
            else:
                lues += 1
                try:
                    trouvees = lire_page(site.ouvrir(url))
                except PageIgnoree as e:
                    journal(f"  ⚠ Page laissée de côté : {e}.")
                    continue
                nom_dep = _PAGE_METIER.fullmatch(url)[2]
                for o in trouvees:
                    if stop():
                        break
                    _situer(o, nom_dep)
                if not trouvees:
                    illisibles += 1
                elif not stop():
                    cache.ecrire(url, [o.to_dict() for o in trouvees])
            for o in trouvees:
                if o.date_publication and o.date_publication < limite:
                    vieilles += 1
                elif len(offres) < offres_max:
                    offres.setdefault(o.cle, o)
    except SiteArrete as e:
        if not stop():
            journal(f"  ✖ France Travail : {e}. Les offres déjà lues sont gardées.")
    finally:
        cache.fermer()
    journal(f"  {len(offres)} offres ({lues} pages ouvertes, {reprises} déjà lues récemment, "
            f"{vieilles} offres de plus de {jours_max} jours écartées)")
    if laissees:
        journal(f"  {laissees} pages laissées de côté : {pages_max} au maximum par recherche.")
    if illisibles:
        journal(f"  ⚠ Aucune offre lue sur {illisibles} page(s) : pas d'offre en ce moment, ou le site a changé.")
    return list(offres.values())
