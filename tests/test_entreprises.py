"""Tests des sites d'entreprises (sans Internet, offres inventées)."""
import json
import os
import tempfile
from datetime import date, timedelta
from types import SimpleNamespace

os.environ.setdefault("RECHERCHE_EMPLOI_DIR", tempfile.mkdtemp())

import pytest

from rechercheemploi import config, geo, recherche
from rechercheemploi.sources import bot, entreprises

HIER = (date.today() - timedelta(days=1)).isoformat()
DEPART = {"lat": 48.9, "lon": 2.44, "insee": "93008", "ville": "Bobigny"}
COMMUNES = {"93": [("Bobigny", 48.907, 2.44), ("Saint-Ouen-sur-Seine", 48.91, 2.33), ("L'Île-Saint-Denis", 48.93, 2.33)],
            "75": [("Paris", 48.859, 2.347)], "77": [("Meaux", 48.96, 2.88)]}
LIDL = "https://emplois.lidl.fr/jobs/"
MONOPRIX = "https://recrutement.monoprix.fr/fr/annonce/"
VEOLIA = "https://jobs.veolia.com/fr/emploi/"


@pytest.fixture
def site(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    s = SimpleNamespace(pages={}, demandes=[])

    def get(url, **k):
        s.demandes.append(url)
        code, texte = s.pages.get(url, (404, ""))
        nature = "application/xml" if url.endswith(".xml") else "text/html"
        return SimpleNamespace(status_code=code, content=texte.encode(), text=texte, headers={"Content-Type": nature})
    monkeypatch.setattr(bot.requests, "get", get)
    monkeypatch.setattr(geo, "departements_autour", lambda d, r: ["93", "75", "77"])
    monkeypatch.setattr(geo, "communes", lambda dep: [
        {"nom": n, "lat": a, "lon": b, "region": "Île-de-France"} for n, a, b in COMMUNES[dep]])
    monkeypatch.setattr(geo, "geocoder", lambda a: {"lat": 48.89, "lon": 2.36, "insee": "75118"} if "Dormoy" in a else None)
    return s


def _plan(*offres):
    return "<urlset>" + "".join(f"<url><loc>{u}</loc><lastmod>{d}T08:00:00Z</lastmod></url>" for u, d in offres) + "</urlset>"


def _fiche(titre, adresse, page="", **plus):
    lieu = {"@type": "Place", "address": {"addressCountry": "FR", **adresse}}
    if "geo" in plus:
        lieu["geo"] = plus.pop("geo")
    job = {"@type": "JobPosting", "title": titre, "datePosted": HIER, "description": "<p>Accueil des clients</p>",
           "hiringOrganization": {"name": "FR-GES0002"}, "jobLocation": lieu, **plus}
    return f'<title>{page}</title><script type="application/ld+json">{json.dumps(job)}</script>'


def _chercher(nom, mots="employé de caisse", messages=None):
    return entreprises.rechercher(nom, mots, DEPART, 25, pause=0,
                                  journal=messages.append if messages is not None else lambda m: None)


def test_lidl_ouvre_seulement_les_offres_proches(site):
    ici, loin = LIDL + "employe-de-caisse-h-f-saint-ouen-sur-seine-1", LIDL + "employe-de-caisse-h-f-meaux-2"
    autre, vieille = LIDL + "directeur-de-region-h-f-bobigny-3", LIDL + "employe-de-caisse-h-f-bobigny-4"
    expiree = LIDL + "employe-de-caisse-h-f-bobigny-5"
    site.pages = {
        "https://emplois.lidl.fr/sitemap-jobs.xml": (200, _plan((ici, HIER), (loin, HIER), (autre, HIER),
                                                                (vieille, "2020-01-01"), (expiree, HIER))),
        ici: (200, _fiche("Employé de caisse (H/F)", {"postalCode": "93400", "addressLocality": "Saint-Ouen",
                                                      "streetAddress": "1 rue Fictive"},
                          geo={"latitude": 48.912, "longitude": 2.334})),
        expiree: (200, _fiche("Employé de caisse", {"postalCode": "93000"}, validThrough="2020-01-01"))}
    messages = []
    (o,) = _chercher("Lidl", messages=messages)
    assert (o.source, o.source_id, o.entreprise, o.lat) == ("Lidl", "1", "Lidl", 48.912)
    assert o.lieu == "1 rue Fictive 93400 Saint-Ouen" and o.url == ici and o.description == "Accueil des clients"
    assert not {loin, autre, vieille} & set(site.demandes)
    _chercher("Lidl", messages=messages)
    assert site.demandes.count(ici) == site.demandes.count(expiree) == 1 and "2 fiches déjà lues" in messages[-1]


def test_monoprix_adresse_et_contrat(site):
    paris, homonyme = MONOPRIX + "10-employe-de-caisse-fh-75018-paris", MONOPRIX + "11-employe-de-caisse-fh-59000-bobigny"
    site.pages = {
        "https://recrutement.monoprix.fr/fr/sitemap.xml": (200, _plan((paris, HIER), (homonyme, HIER))),
        paris: (200, _fiche("Employé de caisse F/H", {"postalCode": "75018", "addressLocality": "Paris",
                                                      "streetAddress": "60 Rue Marx Dormoy"},
                            page="Emploi - Employé de caisse F/H CDD, 1 mois", employmentType=["PART_TIME", "TEMPORARY"]))}
    (o,) = _chercher("Monoprix")
    assert (o.contrat, o.contrat_detail, o.lat) == ("CDD", "temps partiel", 48.89) and homonyme not in site.demandes


def test_veolia_autre_region_ecartee(site):
    a, b = VEOLIA + "bobigny/assistant-e-administratif-ve-h-f/3091/20", VEOLIA + "paris/assistant-administratif/3091/21"
    site.pages = {
        "https://jobs.veolia.com/fr/sitemap.xml": (200, _plan((a, HIER), (b, HIER))),
        a: (200, _fiche("Assistant(e) administratif(ve)", {"addressLocality": "Bobigny", "postalCode": "",
                                                           "addressRegion": "Île-de-France"}, employmentType="CDI")),
        b: (200, _fiche("Assistant administratif", {"addressLocality": "Paris", "addressRegion": "Texas"}))}
    (o,) = _chercher("Veolia", "assistant administratif")
    assert (o.lieu, o.contrat, o.contrat_detail, o.lat) == ("93 - Bobigny", "CDI", "", 48.907)


def test_annonce_ancienne_encore_ouverte(site):
    a, b = LIDL + "caissier-h-f-bobigny-30", LIDL + "caissier-h-f-bobigny-31"
    il_y_a = {n: (date.today() - timedelta(days=n)).isoformat() for n in (90, 400)}
    adresse = {"postalCode": "93000", "addressLocality": "Bobigny"}
    site.pages = {"https://emplois.lidl.fr/sitemap-jobs.xml": (200, _plan((a, HIER), (b, HIER))),
                  a: (200, _fiche("Caissier", adresse, datePosted=il_y_a[90])),
                  b: (200, _fiche("Caissier", adresse, datePosted=il_y_a[400]))}
    assert [o.date_publication for o in _chercher("Lidl", "caissier")] == [il_y_a[90]]


def test_refus_robots_et_pages_limitees(site):
    messages, plan = [], "https://emplois.lidl.fr/sitemap-jobs.xml"
    site.pages = {plan: (403, "")}
    assert _chercher("Lidl", messages=messages) == [] and "403" in messages[0]
    site.demandes.clear()
    site.pages = {"https://emplois.lidl.fr/robots.txt": (200, "User-agent: *\nDisallow: /"), plan: (200, "x")}
    assert _chercher("Lidl", messages=messages) == [] and plan not in site.demandes
    site.pages = {plan: (200, _plan(*((f"{LIDL}employe-de-caisse-h-f-bobigny-{i}", HIER) for i in range(100, 140))))}
    site.demandes.clear()
    _chercher("Lidl")
    assert len(site.demandes) == 1 + entreprises.SITES["Lidl"].pages  # robots.txt, puis le plan et les fiches
    assert entreprises.rechercher("Lidl", "caisse", None, journal=messages.append) == [] and "adresse" in messages[-1]


def test_villes():
    villes = {"saint ouen": {"departement": "93"}, "ouen": {"departement": "93"}, "paris": {"departement": "75"}}

    def lire(nom, url):
        return entreprises._titre_et_ville(entreprises.SITES[nom].fiche.match(url), villes)
    assert lire("Lidl", LIDL + "equipier-35h-cdd-st-ouen-7") == ("equipier 35h cdd", villes["saint ouen"])
    assert lire("Lidl", LIDL + "equipier-h-f-bourg-saint-ouen-7") is None  # « Bourg-Saint-Ouen » n'est pas « Saint-Ouen »
    assert lire("Monoprix", MONOPRIX + "7-chef-de-secteur-paris") == ("chef de secteur", villes["paris"])
    assert lire("Veolia", VEOLIA + "paris-15/acheteur/3091/7") == ("acheteur", villes["paris"])


def test_communes_en_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    appels = []

    def get(url, **k):
        appels.append(url)
        return SimpleNamespace(ok=True, json=lambda: [
            {"nom": "Bobigny", "centre": {"type": "Point", "coordinates": [2.44, 48.9]}, "region": {"nom": "Île-de-France"}}])
    monkeypatch.setattr(geo.requests, "get", get)
    assert geo.communes("93") == geo.communes("93") == [
        {"nom": "Bobigny", "lat": 48.9, "lon": 2.44, "region": "Île-de-France"}] and len(appels) == 1


def test_seules_les_entreprises_cochees():
    r = {**config.DEFAULTS, "csp_site": False, "meteojob_site": False, "entreprises": ["Veolia", "Lidl"]}
    assert [n for n, _ in recherche._sources(r, "caisse", DEPART, lambda: False, 30)] == ["Lidl", "Veolia"]
    assert config.source_configuree(r) and not config.source_configuree({**r, "entreprises": []})
    assert config.DEFAULTS["entreprises"] == list(entreprises.SITES)
