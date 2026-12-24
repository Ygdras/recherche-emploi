"""Tests de la source « France Travail (site public) », sans Internet. Lancer : python -m pytest"""
import os
import tempfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("RECHERCHE_EMPLOI_DIR", tempfile.mkdtemp())

import pytest

from rechercheemploi import config, geo, recherche, verification
from rechercheemploi.models import Offre
from rechercheemploi.sources import francetravail_site as fts

FIXTURES = Path(__file__).parent / "fixtures"
ROBOTS, SITEMAP, METIER = ((FIXTURES / f"francetravail_{n}").read_text(encoding="utf-8")
                           for n in ("robots.txt", "sitemap.xml", "metier.html"))
BASE = fts.SITE + "/offres/emploi/"
DEPART = {"lat": 48.9, "lon": 2.44, "insee": "93010", "ville": "Bondy"}
METIERS = ["secretaire", "secretaire-administratif", "secretaire-medical", "receptionniste", "commercial",
           "expert-comptable", "comptable", "chauffeur-livreur", "infirmier"]


class _FauxSite:
    """Imite requests.get ; toute page métier renvoie la page enregistrée, sauf indication contraire."""
    def __init__(self, monkeypatch, tmp_path, pages=None, departements=("93",)):
        self.pages = {fts.SITE + "/robots.txt": (200, ROBOTS), fts.SITEMAP: (200, SITEMAP), **(pages or {})}
        self.demandes, self.agents = [], set()
        monkeypatch.setattr(config, "DATA_DIR", tmp_path)
        monkeypatch.setattr(fts.requests, "get", self.get)
        monkeypatch.setattr(geo, "commune", lambda nom, dep: {"lat": 48.88, "lon": 2.41})
        monkeypatch.setattr(geo, "departements_autour", lambda d, r: list(departements))

    def get(self, url, headers=None, **k):
        self.demandes.append(url)
        self.agents.add(headers["User-Agent"])
        code, contenu = self.pages.get(url, (200, METIER))
        entetes = {"Location": contenu} if code in (301, 302) else {}
        return SimpleNamespace(status_code=code, content=contenu.encode("utf-8"), text=contenu, headers=entetes)

    def chercher(self, mots="secrétaire médicale", **k):
        messages = []
        offres = fts.rechercher(mots, DEPART, journal=messages.append, pause=0, **k)
        return offres, "\n".join(messages)

    @property
    def metiers_lus(self):
        return [u.removeprefix(BASE) for u in self.demandes if u.startswith(BASE)]


def test_robots_txt_reel(monkeypatch, tmp_path):
    _FauxSite(monkeypatch, tmp_path)
    s = fts.Site(pause=0)
    for permis in (BASE + "secretaire/seine-saint-denis/s1m1d93", fts.SITEMAP, fts.SITE + "/offres/recherche/detail/111AAAA"):
        assert s.autorise(permis), permis
    for interdit in ("/offres/recherche?motsCles=accueil", "/offres/emploi.x:y/20-39?t:ac=secretaire", "/compte/",
                     "/offres/selection", "/offres/emploi:redirection/1"):
        assert not s.autorise(fts.SITE + interdit), interdit


def test_robotparser_est_bien_consulte(monkeypatch, tmp_path):
    _FauxSite(monkeypatch, tmp_path)
    s = fts.Site(pause=0)
    s.autorise(fts.SITEMAP)
    standard, robots = s._regles
    assert not standard.can_fetch(fts.USER_AGENT, fts.SITE + "/compte/")   # malgré la ligne vide du fichier
    monkeypatch.setattr(robots, "autorise", lambda u: True)
    assert not s.autorise(fts.SITE + "/compte/")


def test_lecture_d_une_page():
    offres = fts.lire_page(METIER, date(2026, 12, 21))
    assert [o.source_id for o in offres] == ["111AAAA", "2222222", "333BBBB", "4444444"]
    a, b, c, d = offres
    assert (a.titre, a.entreprise, a.lieu) == ("SECRÉTAIRE ADMINISTRATIVE (H/F)", "ENTREPRISE EXEMPLE", "93 - Les Lilas")
    assert (a.contrat, a.contrat_detail, a.date_publication) == ("CDD", "Temps plein", "2026-12-12")
    assert a.description.startswith("- Accueil téléphonique & contact clients.\n- Suivi")
    assert a.url == "https://candidat.francetravail.fr/offres/recherche/detail/111AAAA" and a.email_contact == ""
    assert (b.contrat, b.contrat_detail, b.date_publication) == ("CDI", "", "2026-12-21")
    assert (c.contrat, c.entreprise, c.lieu, c.date_publication) == ("Intérim", "", "93 - Pantin", "2026-12-20")
    assert d.date_publication == "2026-11-20" and "hors des offres" not in d.description


@pytest.mark.parametrize("terme, attendu", [
    ("Secrétaire", ["secretaire", "secretaire-administratif", "secretaire-medical"]),
    ("secrétaires médicales", ["secretaire-medical", "secretaire"]),
    ("agent(e) d'accueil", ["receptionniste"]),
    ("comptable fournisseurs", ["comptable"]),
    ("assistant commercial", []),
    ("infirmière", ["infirmier"]),
    ("astronaute", []), ("H/F", [])])
def test_mots_cles_vers_metiers(terme, attendu):
    assert fts.metiers_pour(terme, METIERS) == attendu


def test_recherche_et_cache(monkeypatch, tmp_path):
    site = _FauxSite(monkeypatch, tmp_path)
    offres, journal = site.chercher()
    assert [o.source_id for o in offres] == ["111AAAA", "2222222", "333BBBB"]  # celle de plus de 30 jours est écartée
    assert offres[0].lat == 48.88 and offres[1].lat is None                    # « Seine-Saint-Denis » n'est pas une ville
    assert site.demandes[:2] == [fts.SITE + "/robots.txt", fts.SITEMAP]
    assert site.metiers_lus == ["secretaire-medical/seine-saint-denis/s3m1d93", "secretaire/seine-saint-denis/s1m1d93"]
    assert site.agents == {fts.USER_AGENT} and "usage personnel" in fts.USER_AGENT
    assert "3 offres (2 pages ouvertes" in journal
    site.demandes.clear()
    encore, journal = site.chercher()
    assert [o.to_dict() for o in encore] == [o.to_dict() for o in offres]
    assert site.demandes == [] and "2 déjà lues récemment" in journal


def test_limites_et_departements_voisins(monkeypatch, tmp_path):
    site = _FauxSite(monkeypatch, tmp_path, departements=("93", "75", "01"))
    _, journal = site.chercher("comptable; accueil; astronaute", pages_max=3)
    assert site.metiers_lus == ["comptable/seine-saint-denis/s6m2d93", "receptionniste/seine-saint-denis/s4m1d93",
                                "expert-comptable/seine-saint-denis/s6m1d93"]
    assert "6 pages laissées de côté" in journal and "« astronaute » : pas de page métier" in journal
    offres, _ = site.chercher("comptable", offres_max=2)
    assert len(offres) == 2


def test_nouveautes_seulement(monkeypatch, tmp_path):
    offres, _ = _FauxSite(monkeypatch, tmp_path).chercher(jours_max=3)
    assert [o.source_id for o in offres] == ["2222222", "333BBBB"]


@pytest.mark.parametrize("reponse, message", [
    ((403, ""), "refuse les robots (erreur 403)"), ((429, ""), "erreur 429"),
    ((200, "<title>Captcha</title>"), "CAPTCHA")])
def test_arret_au_premier_refus(monkeypatch, tmp_path, reponse, message):
    site = _FauxSite(monkeypatch, tmp_path, {BASE + "secretaire/seine-saint-denis/s1m1d93": reponse})
    offres, journal = site.chercher("secrétaire médicale; comptable")
    assert message in journal and len(offres) == 3   # les offres déjà lues sont gardées
    assert site.metiers_lus[-1].startswith("secretaire/") and len(site.metiers_lus) == 3


@pytest.mark.parametrize("reponse", [(403, ""), (503, ""), (200, "<html>Maintenance</html>")])
def test_sans_robots_txt_on_ne_lit_rien(monkeypatch, tmp_path, reponse):
    site = _FauxSite(monkeypatch, tmp_path, {fts.SITE + "/robots.txt": reponse})
    offres, journal = site.chercher()
    assert offres == [] and "✖" in journal and len(site.demandes) == 1


def test_page_devenue_interdite_ou_deplacee(monkeypatch, tmp_path):
    site = _FauxSite(monkeypatch, tmp_path, {
        BASE + "secretaire-medical/seine-saint-denis/s3m1d93": (302, "/offres/recherche?motsCles=secretaire"),
        BASE + "secretaire/seine-saint-denis/s1m1d93": (302, "https://ailleurs.fr/")})
    offres, journal = site.chercher()
    assert offres == [] and "interdite aux robots" in journal and "autre site" in journal
    assert not any("motsCles" in u or "ailleurs" in u for u in site.demandes)


def test_page_sans_offre_et_adresse_absente(monkeypatch, tmp_path):
    site = _FauxSite(monkeypatch, tmp_path, {BASE + "commercial/seine-saint-denis/s5m1d93": (200, "<h1>0 offre</h1>")})
    offres, journal = site.chercher("commercial")
    assert offres == [] and "le site a changé" in journal
    messages = []
    assert fts.rechercher("commercial", None, journal=messages.append) == [] and "adresse de départ" in messages[-1]


def test_pause_et_arret_demande(monkeypatch, tmp_path):
    _FauxSite(monkeypatch, tmp_path)
    horloge = [0.0]
    monkeypatch.setattr(fts.time, "monotonic", lambda: horloge[0])
    monkeypatch.setattr(fts.time, "sleep", lambda s: horloge.__setitem__(0, horloge[0] + s))
    assert fts.PAUSE_S >= 2
    fts.rechercher("comptable", DEPART, journal=lambda m: None)
    assert horloge[0] == pytest.approx(3 * fts.PAUSE_S)   # robots, sitemap, 2 pages : 3 attentes
    messages = []
    assert fts.rechercher("comptable", DEPART, journal=messages.append, stop=lambda: True) == []
    assert "✖" not in "\n".join(messages)


def test_utilisee_seulement_si_cochee_et_sans_cle(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    appels = []
    monkeypatch.setattr(recherche.francetravail_site, "rechercher",
                        lambda *a, **k: appels.append(k["jours_max"]) or [Offre(fts.SOURCE, "1", "Secrétaire", contrat="CDI")])
    monkeypatch.setattr(recherche.francetravail.FranceTravail, "rechercher", lambda *a, **k: [])
    r = {**config.DEFAULTS, "mots_cles": "secrétaire", "csp_site": False, "meteojob_site": False, "entreprises": []}
    assert r["ft_site"] is False
    with pytest.raises(ValueError, match="Aucune source"):
        recherche.lancer(r, journal=lambda m: None)
    recherche.lancer({**r, "ft_site": True, "ft_client_id": "a", "ft_client_secret": "b"}, journal=lambda m: None)
    assert appels == []
    assert len(recherche.lancer({**r, "ft_site": True}, journal=lambda m: None, jours_max=3)) == 1 and appels == [3]

    def panne(*a, **k):
        raise KeyError("x")
    monkeypatch.setattr(recherche.francetravail_site, "rechercher", panne)
    messages = []
    assert recherche.lancer({**r, "ft_site": True}, journal=messages.append) == []
    assert any("lecture impossible" in m for m in messages)


def test_verification_en_ligne(monkeypatch, tmp_path):
    d = fts.SITE + "/offres/recherche/detail/"
    site = _FauxSite(monkeypatch, tmp_path, {d + "A1": (200, '<descriptif-offre id-offre="A1">'), d + "A2": (404, ""),
                                             d + "A3": (200, "Accueil"), d + "A4": (429, "")})
    monkeypatch.setattr(fts.time, "sleep", lambda s: None)
    monkeypatch.setattr(fts, "PAUSE_S", 0)
    monkeypatch.setattr(verification.francetravail_site.Site.__init__, "__defaults__", (lambda: False, 0))
    lignes = [{"cle": i, "offre": Offre(fts.SOURCE, i, "x", url=d + i)} for i in ("A1", "A2", "A3", "A4", "A5")]
    assert verification.verifier(lignes) == {"A1": True, "A2": False, "A3": None, "A4": None, "A5": None}
    assert d + "A5" not in site.demandes


def test_geo_commune_et_departements(monkeypatch):
    def reponse(*codes):
        return SimpleNamespace(ok=True, json=lambda: {"features": [
            {"geometry": {"coordinates": [2.0, 48.0 + i]}, "properties": {"citycode": c}} for i, c in enumerate(codes)]})
    monkeypatch.setattr(geo, "_cache", {})
    monkeypatch.setattr(geo.requests, "get", lambda *a, **k: reponse("97411", "93066"))
    assert geo.commune("Saint-Denis", "93") == {"lat": 49.0, "lon": 2.0}
    assert geo.commune("Saint-Denis", "974") == {"lat": 48.0, "lon": 2.0}
    assert geo.commune("Saint-Denis", "11") is None
    codes = iter(["75101", "93001", "94001"] * 6)
    monkeypatch.setattr(geo.requests, "get", lambda *a, **k: reponse(next(codes)))
    assert geo.departements_autour(DEPART, 20) == ["93", "75", "94"]
    assert geo.departements_autour(DEPART, 0) == ["93"]

    def panne(*a, **k):
        raise geo.requests.ConnectionError
    monkeypatch.setattr(geo.requests, "get", panne)
    assert geo.departements_autour(DEPART, 40) == ["93"]
