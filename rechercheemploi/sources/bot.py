"""Bot : lit les pages d'offres publiques choisies par l'utilisateur (sans clé API).

Il ouvre chaque page indiquée dans Paramètres, suit les liens d'offres du même site et lit les données
« JobPosting » (JSON-LD, schema.org) que beaucoup de sites publient pour Google.

Il reste poli : robots.txt respecté, une pause entre deux pages, un nombre de pages limité, un nom honnête.
Si un site refuse (401, 403, 429, CAPTCHA), il s'arrête pour ce site et ne contourne rien. LinkedIn est exclu.
"""
import hashlib
import html
import json
import re
import time
import unicodedata
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

import requests

from .. import geo, salaire
from ..models import Offre

USER_AGENT = "RechercheEmploi/1.0"
PAGES_MAX = 30         # par recherche, tous sites confondus
PAUSE_S = 3.0          # entre deux pages d'un même site
PAUSE_MAX_S = 30.0     # si robots.txt demande plus, on renonce au site
REDIRECTIONS_MAX = 5
REFUS = (401, 403, 429)
_EXCLUS = ("linkedin.com", "lnkd.in")
_CAPTCHA = ("verify you are human", "verifying you are human", "are you a robot", "<title>just a moment",
            "vérifiez que vous êtes humain", "êtes-vous un robot", "geo.captcha-delivery.com")
_LIEN_OFFRE = re.compile(r"offre|emploi|job|career|carriere|poste|position|recrut|vacanc|annonce", re.I)
_FICHIER = re.compile(r"\.(pdf|docx?|xlsx?|zip|jpe?g|png|gif|svg|webp|mp4|css|js|xml|rss)$", re.I)
_PAR_AN = {"HOUR": salaire.HEURES_AN, "DAY": salaire.HEURES_AN / 7, "WEEK": 52, "MONTH": 12, "YEAR": 1}
_UNITES = {"HOUR": "heure", "DAY": "jour", "WEEK": "semaine", "MONTH": "mois", "YEAR": "an"}


class SiteArrete(Exception):
    """On ne va pas plus loin sur ce site ; le message est affichable tel quel."""


class PageIgnoree(Exception):
    """Cette page est laissée de côté, le site continue."""


# ------------------------------------------------------------------ robots.txt
class Robots:
    """Règles robots.txt (RFC 9309). urllib.robotparser n'est pas utilisé : selon la version de Python, il ignore
    les jokers « * » et « $ », très courants sur les sites d'emploi, et ouvrirait donc des pages interdites."""

    def __init__(self, texte: str):
        groupes: dict[str, dict] = {}
        agents: list[str] = []
        regles_vues = False
        for ligne in texte.lstrip("\ufeff").splitlines():
            cle, sep, valeur = ligne.split("#", 1)[0].partition(":")
            if not sep:
                continue
            cle, valeur = cle.strip().lower(), valeur.strip()
            if cle == "user-agent":
                if regles_vues:
                    agents, regles_vues = [], False
                agents.append(valeur.lower())
                groupes.setdefault(valeur.lower(), {"regles": [], "pause": 0.0})
            elif cle in ("allow", "disallow", "crawl-delay"):
                regles_vues = True
                for a in agents:
                    if cle == "crawl-delay":
                        try:
                            groupes[a]["pause"] = float(valeur)
                        except ValueError:
                            pass
                    elif valeur:
                        groupes[a]["regles"].append((valeur, cle == "allow"))
        nom = USER_AGENT.split("/")[0].lower()
        groupe = groupes.get(nom) or groupes.get("*") or {"regles": [], "pause": 0.0}
        self.pause = groupe["pause"]
        self.regles = [(len(motif), permis, self._regex(motif)) for motif, permis in groupe["regles"]]

    @staticmethod
    def _regex(motif: str) -> re.Pattern:
        fin = motif.endswith("$")
        corps = ".*".join(re.escape(unquote(m)) for m in motif.rstrip("$").split("*"))
        return re.compile(corps + ("$" if fin else ""), re.S)

    def autorise(self, url: str) -> bool:
        u = urlsplit(url)
        chemin = unquote((u.path or "/") + (f"?{u.query}" if u.query else ""))
        trouvees = [(longueur, permis) for longueur, permis, rx in self.regles if rx.match(chemin)]
        return max(trouvees)[1] if trouvees else True  # la règle la plus précise gagne ; à égalité, « allow »


# ------------------------------------------------------------------ navigation
def _site(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _exclu(url: str) -> bool:
    s = _site(url)
    return any(s == e or s.endswith("." + e) for e in _EXCLUS)


class _Navigateur:
    """Ouvre les pages en respectant robots.txt, la pause et le nombre maximum de pages."""

    def __init__(self, max_pages: int, pause: float, stop):
        self.restantes = max_pages
        self.pause = pause
        self.stop = stop
        self._robots: dict[str, Robots] = {}
        self._dernier: dict[str, float] = {}

    def _get(self, url: str, pause: float, redirections: bool) -> requests.Response:
        site = _site(url)
        fin = self._dernier.get(site, float("-inf")) + pause
        while (reste := fin - time.monotonic()) > 0 and not self.stop():
            time.sleep(min(reste, 0.5))  # par petits bouts : l'arrêt demandé reste rapide
        if self.stop():
            raise SiteArrete("recherche arrêtée")
        try:
            return requests.get(url, timeout=20, allow_redirects=redirections, headers={
                "User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9"})
        except requests.RequestException as e:
            raise SiteArrete("site injoignable") from e
        finally:
            self._dernier[site] = time.monotonic()

    def robots(self, url: str) -> Robots:
        u = urlsplit(url)
        racine = f"{u.scheme}://{u.netloc}"
        if racine not in self._robots:
            r = self._get(racine + "/robots.txt", self.pause, True)
            if r.status_code in (404, 410):  # pas de robots.txt : le site n'interdit rien
                regles = Robots("")
            elif r.status_code == 200:
                regles = Robots(_texte(r))
            else:
                raise SiteArrete(f"robots.txt illisible (erreur {r.status_code}), par prudence le bot n'insiste pas")
            if regles.pause > PAUSE_MAX_S:
                raise SiteArrete(f"le site demande {regles.pause:.0f} s entre deux pages, c'est trop long")
            self._robots[racine] = regles
        return self._robots[racine]

    def ouvrir(self, url: str, types: tuple = ("html",)) -> tuple[str, str]:
        """Renvoie (adresse finale, contenu). `types` : formats acceptés (« xml » pour un plan de site)."""
        for _ in range(REDIRECTIONS_MAX + 1):
            if _exclu(url):
                raise PageIgnoree("LinkedIn interdit les robots")
            if urlsplit(url).scheme not in ("http", "https"):
                raise PageIgnoree("adresse non valable")
            regles = self.robots(url)
            if not regles.autorise(url):
                raise PageIgnoree("le site interdit cette page aux robots (robots.txt)")
            if self.restantes <= 0:
                raise SiteArrete("nombre maximum de pages atteint")
            self.restantes -= 1
            r = self._get(url, max(self.pause, regles.pause), False)
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("Location"):
                url = urljoin(url, r.headers["Location"])  # la nouvelle adresse est vérifiée à son tour
                continue
            if r.status_code in REFUS:
                raise SiteArrete(f"le site refuse les robots (erreur {r.status_code})")
            if r.status_code != 200:
                raise PageIgnoree(f"erreur {r.status_code}")
            if not any(t in r.headers.get("Content-Type", "html").lower() for t in types):
                raise PageIgnoree("ce n'est pas une page web")
            return url, _texte(r)
        raise PageIgnoree("trop de redirections")


def _texte(r: requests.Response) -> str:
    try:
        return r.content.decode("utf-8")
    except UnicodeDecodeError:
        return r.text


# ------------------------------------------------------------------ lecture des pages
class _Page(HTMLParser):
    """Liens (adresse, texte) et blocs JSON-LD d'une page."""

    def __init__(self, contenu: str):
        super().__init__()
        self.liens: list[tuple[str, str]] = []
        self.blocs: list[str] = []
        self._href = None
        self._json = False
        self._morceaux: list[str] = []
        self.feed(contenu)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self._href, self._morceaux = a["href"], []
        elif tag == "script" and "ld+json" in (a.get("type") or "").lower():
            self._json, self._morceaux = True, []

    def handle_data(self, data):
        if self._json or self._href is not None:
            self._morceaux.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._json:
            self.blocs.append("".join(self._morceaux))
            self._json = False
        elif tag == "a" and self._href is not None:
            self.liens.append((self._href, " ".join(" ".join(self._morceaux).split())))
            self._href = None


def _jobpostings(blocs: list[str]) -> list[dict]:
    trouves: list[dict] = []

    def visiter(x):
        if isinstance(x, list):
            for y in x:
                visiter(y)
        elif isinstance(x, dict):
            types = x.get("@type")
            if "JobPosting" in (types if isinstance(types, list) else [types]):
                trouves.append(x)
            else:
                for y in x.values():
                    visiter(y)

    for bloc in blocs:
        try:
            visiter(json.loads(bloc, strict=False))
        except (ValueError, RecursionError):
            pass  # bloc mal écrit par le site
    return trouves


def _liens_offres(page: _Page, base: str, termes: list[str]) -> list[str]:
    """Liens du même site : d'abord ceux qui citent un mot-clé, puis les fiches d'offres, puis les listes et menus."""
    directs, fiches, autres = [], [], []
    for href, texte in page.liens:
        try:
            url = urldefrag(urljoin(base, href.strip()))[0]
            u = urlsplit(url)
            if u.scheme not in ("http", "https") or _site(url) != _site(base) or _FICHIER.search(u.path):
                continue
        except ValueError:
            continue
        nom = unquote(u.path.rstrip("/").rsplit("/", 1)[-1])
        if _correspond(texte, "", termes) or _correspond(nom, "", termes):
            directs.append(url)
        elif _LIEN_OFFRE.search(u.path):
            # « agent-d-accueil-reference-2026-123 » ou « 4567890 » : une fiche ; « page/2 » ou « emploi » : non
            fiche = nom.count("-") >= 3 or re.search(r"-\d|\d-|\d{5}", nom)
            (fiches if fiche else autres).append(url)
    return list(dict.fromkeys(directs + fiches + autres))


# ------------------------------------------------------------------ mots-clés
def _normaliser(texte: str) -> str:
    """Sans accents, ni majuscules, ni ponctuation."""
    t = unicodedata.normalize("NFD", texte.lower().replace("œ", "oe"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", t).split())


def _correspond(titre: str, description: str, termes: list[str]) -> bool:
    """Vrai si l'expression est dans le texte, ou si tous ses mots sont dans le titre (« Agent(e) d'accueil »)."""
    titre_n, tout = _normaliser(titre), " " + _normaliser(f"{titre} {description}")
    mots_titre = titre_n.split()
    for terme in termes:
        t = _normaliser(terme)
        if not t:
            continue
        if " " + t in tout:
            return True
        mots = [m for m in t.split() if len(m) >= 3]
        if mots and all(any(x.startswith(m) for x in mots_titre) for m in mots):
            return True
    return False


# ------------------------------------------------------------------ JobPosting -> Offre
def _premier(x):
    return (x[0] if x else None) if isinstance(x, list) else x


def _chaine(x) -> str:
    """Texte d'une valeur JSON-LD, qui peut être une chaîne, un nombre, une liste ou un objet avec « name »."""
    x = _premier(x)
    if isinstance(x, dict):
        x = x.get("name") or x.get("value")
    return " ".join(html.unescape(str(x)).split()) if isinstance(x, (str, int, float)) else ""


def _sans_balises(x) -> str:
    t = x if isinstance(x, str) else ""
    if "<" not in t:
        t = html.unescape(t)  # certains sites encodent les balises : &lt;p&gt;
    t = re.sub(r"<(br|/p|/li|/div|/h\d)\b[^>]*>", "\n", t, flags=re.I)
    t = html.unescape(re.sub(r"</?[a-zA-Z!][^>]*>", " ", t))
    lignes = (" ".join(ligne.split()) for ligne in t.splitlines())
    return "\n".join(ligne for ligne in lignes if ligne)


def _nombre(x) -> float | None:
    try:
        v = float(str(x).replace("\xa0", "").replace(" ", "").replace(",", "."))
        return v if 0 < v < 1e9 else None
    except ValueError:
        return None


def _contrat(types: str, titre: str, description: str) -> str:
    for i, texte in enumerate((types, titre, description)):
        t = " " + _normaliser(texte) + " "
        regles = [("Intérim", r" (interim\w*) "), ("CDD", r" (cdd|contrat a duree determinee) "),
                  ("CDI", r" (cdi|contrat a duree indeterminee) "), ("Freelance", r" (freelance|contractor) ")]
        if i < 2:  # « alternance » dans une description ne désigne pas forcément le contrat
            regles.append(("Alternance", r" (alternan\w*|apprenti\w*) "))
        trouves = [(m.start(), nom) for nom, rx in regles if (m := re.search(rx, t))]
        if trouves:
            return min(trouves)[1]
    return "CDD" if "TEMPORARY" in types.upper() else "Autre"


def _salaire(base) -> tuple[str, float | None, float | None]:
    base = _premier(base)
    if isinstance(base, str):
        return (_chaine(base), *salaire.annuel(base))
    if isinstance(base, (int, float)):
        base = {"value": base}
    if not isinstance(base, dict):
        return "", None, None
    v = _premier(base.get("value"))
    v = v if isinstance(v, dict) else {"value": v}
    bas = _nombre(v.get("minValue")) or _nombre(v.get("value")) or _nombre(v.get("maxValue"))
    haut = _nombre(v.get("maxValue")) or bas
    if not bas:
        return "", None, None
    bas, haut = min(bas, haut), max(bas, haut)
    unite = str(v.get("unitText") or base.get("unitText") or "").upper()
    devise = str(base.get("currency") or v.get("currency") or "EUR").upper()
    texte = f"{bas:.10g}" if bas == haut else f"{bas:.10g} à {haut:.10g}"
    texte += f" {'€' if devise == 'EUR' else devise}" + (f" / {_UNITES[unite]}" if unite in _UNITES else "")
    if devise != "EUR":
        return texte, None, None
    if unite in _PAR_AN:
        return texte, round(bas * _PAR_AN[unite]), round(haut * _PAR_AN[unite])
    return (texte, *salaire.annuel(texte))


def _date(x) -> str:
    """Date au format AAAA-MM-JJ, ou vide."""
    try:
        return date.fromisoformat(_chaine(x)[:10]).isoformat()
    except ValueError:
        return ""


def _convertir(job: dict, page: str) -> tuple[Offre, bool] | None:
    """Renvoie (offre, en France ?) ou None si l'annonce n'a pas de titre."""
    job = {k[:1].lower() + k[1:]: v for k, v in job.items()}  # certains sites écrivent « Description »
    titre = _chaine(job.get("title"))
    if not titre:
        return None
    endroit = _premier(job.get("jobLocation"))
    endroit = endroit if isinstance(endroit, dict) else {"address": endroit}
    adresse = _premier(endroit.get("address"))
    pays, lieu = "", _chaine(adresse)
    if isinstance(adresse, dict):
        pays = _chaine(adresse.get("addressCountry"))
        cp = _chaine(adresse.get("postalCode"))
        ville = re.sub(r",\s*France$", "", _chaine(adresse.get("addressLocality")), flags=re.I)
        lieu = f"{cp if re.fullmatch(r'[0-9]{4,5}', cp) else ''} {ville}".strip() or _chaine(adresse.get("addressRegion"))
    france = pays.lower() in ("", "fr", "fra", "france")
    if not france:
        lieu = f"{lieu} ({pays})".strip()
    if not lieu and "TELECOMMUTE" in _chaine(job.get("jobLocationType")).upper():
        lieu = "Télétravail"
    coord = _premier(endroit.get("geo"))
    coord = coord if isinstance(coord, dict) else {}
    try:
        lat, lon = float(coord["latitude"]), float(coord["longitude"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat, lon) == (0, 0):
            lat = lon = None
    except (KeyError, TypeError, ValueError):
        lat = lon = None

    types = job.get("employmentType")
    types = " ".join(_chaine(t) for t in (types if isinstance(types, list) else [types]))
    description = _sans_balises(job.get("description"))
    texte, smin, smax = _salaire(job.get("baseSalary"))
    contact = _premier(job.get("applicationContact"))
    courriel = _chaine(contact.get("email")) if isinstance(contact, dict) else ""
    url = page
    if isinstance(job.get("url"), str):
        try:
            propre = urljoin(page, job["url"].strip())
        except ValueError:
            propre = ""
        if propre.startswith(("http://", "https://")):
            url = propre
    entreprise = _chaine(job.get("hiringOrganization"))
    return Offre(
        source="Bot", source_id=hashlib.sha1(f"{url}|{titre}|{entreprise}|{lieu}".encode()).hexdigest()[:16],
        titre=titre, entreprise=entreprise, lieu=lieu, lat=lat, lon=lon,
        contrat=_contrat(types, titre, description), contrat_detail=types.replace("_", " ").lower(),
        salaire_texte=texte, salaire_min=smin, salaire_max=smax, description=description, url=url,
        email_contact=courriel.removeprefix("mailto:") if "@" in courriel else "",
        date_publication=_date(job.get("datePosted")),
    ), france


def _situer(o: Offre) -> None:
    """Coordonnées du lieu, pour que les filtres de distance et de trajet s'appliquent aussi aux offres du bot."""
    try:
        g = geo.geocoder(o.lieu)
    except (requests.RequestException, ValueError, KeyError):
        return
    if g:
        o.lat, o.lon = g["lat"], g["lon"]


# ------------------------------------------------------------------ recherche
def adresses(texte: str) -> list[str]:
    """Une adresse par ligne ; « https:// » est ajouté s'il manque. ValueError si une ligne n'est pas une adresse."""
    res = []
    for ligne in texte.splitlines():
        ligne = ligne.strip()
        if not ligne:
            continue
        url = ligne if "://" in ligne else "https://" + ligne
        try:
            valable = urlsplit(url).scheme in ("http", "https") and "." in _site(url) and " " not in url
        except ValueError:
            valable = False
        if not valable:
            raise ValueError(f"« {ligne} » n'est pas une adresse de page web.")
        if _exclu(url):
            raise ValueError("LinkedIn interdit les robots et bannit les comptes : utilisez plutôt les alertes e-mail "
                             "(onglet « LinkedIn et autres sites »).")
        res.append(url)
    return list(dict.fromkeys(res))


def rechercher(urls: list[str], mots_cles: str, journal=print, stop=lambda: False, max_pages: int = PAGES_MAX,
               jours_max: int = 30, pause: float = PAUSE_S) -> list[Offre]:
    """`mots_cles` : expressions séparées par « ; ». Une offre est gardée si elle correspond à l'une d'elles."""
    termes = [t.strip() for t in mots_cles.split(";") if t.strip()]
    nav = _Navigateur(max_pages, pause, stop)
    offres: dict[str, Offre] = {}
    vues: set[str] = set()
    arretes: set[str] = set()
    aujourdhui = date.today()
    trop_vieille = (aujourdhui - timedelta(days=jours_max)).isoformat()

    def lire(url: str) -> tuple[_Page, str, int]:
        vues.add(url)
        finale, contenu = nav.ouvrir(url)
        vues.add(finale)
        page = _Page(contenu)
        jobs = _jobpostings(page.blocs)
        if not jobs and any(m in contenu.lower() for m in _CAPTCHA):
            raise SiteArrete("le site demande un CAPTCHA")
        for job in jobs:
            res = _convertir(job, finale)
            if not res:
                continue
            o, france = res
            fin = _date(job.get("validThrough"))
            if (fin and fin < aujourdhui.isoformat()) or (o.date_publication and o.date_publication < trop_vieille):
                continue
            if o.cle in offres or not _correspond(o.titre, o.description, termes):
                continue
            if o.lat is None and o.lieu and france and o.lieu != "Télétravail":
                _situer(o)
            offres[o.cle] = o
        return page, finale, len(jobs)

    for i, url in enumerate(urls):
        if stop():
            break
        site = _site(url)
        if site in arretes or url in vues:
            continue
        journal(f"Bot : {site}…")
        # pages partagées entre les adresses restantes, pour que la première ne prenne pas tout
        reserve = nav.restantes - max(1, nav.restantes // (len(urls) - i))
        avant, annonces, ouvertes = len(offres), 0, nav.restantes
        try:
            page, finale, n = lire(url)
            annonces += n
            for lien in _liens_offres(page, finale, termes):
                if stop() or nav.restantes <= reserve:
                    break
                if lien in vues:
                    continue
                try:
                    annonces += lire(lien)[2]
                except PageIgnoree:
                    pass  # une offre illisible ou interdite : on passe à la suivante
        except PageIgnoree as e:
            journal(f"  ✖ {site} : {e}.")
            continue
        except SiteArrete as e:
            if not stop():
                arretes.add(site)
                journal(f"  ✖ {site} : {e}.")
        except Exception:  # noqa: BLE001 - une page bizarre ne doit pas arrêter les autres sites
            journal(f"  ✖ {site} : page impossible à lire.")
        journal(f"  {len(offres) - avant} offres retenues ({annonces} annonces lues, "
                f"{ouvertes - nav.restantes} pages ouvertes)")
        if not annonces and site not in arretes and not stop():
            journal("  ⚠ Aucune annonce lisible par le bot sur cette page ni derrière ses liens.")
    inconnus = sum(o.contrat == "Autre" for o in offres.values())
    if inconnus:
        journal(f"  Bot : {inconnus} offre(s) sans type de contrat précis, visibles si « Autre » est coché.")
    return list(offres.values())
