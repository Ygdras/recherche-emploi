"""Tests du bot (sans Internet). Lancer : python -m pytest"""
import json
import os
import tempfile
from types import SimpleNamespace

os.environ.setdefault("RECHERCHE_EMPLOI_DIR", tempfile.mkdtemp())

import pytest

from rechercheemploi import config, recherche
from rechercheemploi.models import Offre
from rechercheemploi.sources import bot


class _FauxSite:
    """Imite requests.get : {adresse: (code, contenu)} ; une adresse absente renvoie 404."""
    def __init__(self, monkeypatch, pages):
        self.pages, self.demandes = pages, []
        monkeypatch.setattr(bot.requests, "get", self.get)
        monkeypatch.setattr(bot.geo, "geocoder", lambda a: {"lat": 48.9, "lon": 2.4})

    def get(self, url, **k):
        self.demandes.append(url)
        code, contenu = self.pages.get(url, (404, ""))
        entetes = {"Location": contenu} if code in (301, 302) else {"Content-Type": "text/html"}
        return SimpleNamespace(status_code=code, content=contenu.encode("utf-8"), text=contenu, headers=entetes)


def _annonce(titre="Agent(e) d'accueil H/F", **plus):
    job = {"@context": "https://schema.org", "@type": "JobPosting", "title": titre,
           "hiringOrganization": {"@type": "Organization", "name": "ACME"},
           "jobLocation": {"@type": "Place", "address": {"postalCode": "93000", "addressLocality": "Bobigny",
                                                         "addressCountry": "FR"}},
           "employmentType": ["FULL_TIME", "CDI"], "description": "<p>Accueil du public</p><p>Standard &amp; saisie</p>",
           "baseSalary": {"currency": "EUR", "value": {"minValue": 1900, "maxValue": 2100, "unitText": "MONTH"}}}
    job.update(plus)
    return f'<script type="application/ld+json">{json.dumps({"@graph": [job]})}</script>'


def _chercher(urls, mots="agent d'accueil", **k):
    messages = []
    return bot.rechercher(urls, mots, journal=messages.append, pause=0, **k), "\n".join(messages)


def test_suit_les_liens_et_lit_les_offres(monkeypatch):
    site = _FauxSite(monkeypatch, {
        "https://acme.fr/recrutement": (200, '<a href="/offre/1">Agent</a> <a href="/offre/2">Java</a>'
                                             '<a href="/contact">Contact</a><a href="https://autre.fr/offre/3">x</a>'
                                             '<a href="/offre/plaquette.pdf">PDF</a>'),
        "https://acme.fr/offre/1": (200, _annonce()),
        "https://acme.fr/offre/2": (200, _annonce("Développeur Java", description="Java"))})
    offres, journal = _chercher(["https://acme.fr/recrutement"])
    assert len(offres) == 1 and "1 offres retenues (2 annonces lues, 3 pages ouvertes)" in journal
    o = offres[0]
    assert (o.source, o.entreprise, o.lieu, o.contrat) == ("Bot", "ACME", "93000 Bobigny", "CDI")
    assert (o.salaire_min, o.salaire_max, o.lat) == (22800, 25200, 48.9)
    assert o.description == "Accueil du public\nStandard & saisie" and o.url == "https://acme.fr/offre/1"
    assert site.demandes == ["https://acme.fr/robots.txt", "https://acme.fr/recrutement",
                             "https://acme.fr/offre/1", "https://acme.fr/offre/2"]


def test_page_sans_offre(monkeypatch):
    _FauxSite(monkeypatch, {"https://acme.fr/": (200, "<p>Bonjour</p><script type='application/ld+json'>{cassé</script>")})
    offres, journal = _chercher(["https://acme.fr/"])
    assert offres == [] and "Aucune annonce lisible" in journal


def test_respecte_robots_txt(monkeypatch):
    site = _FauxSite(monkeypatch, {"https://acme.fr/robots.txt": (200, "User-agent: *\nDisallow: /"),
                                   "https://acme.fr/offres": (200, _annonce()),
                                   "https://panne.fr/robots.txt": (500, "")})
    offres, journal = _chercher(["https://acme.fr/offres", "https://panne.fr/offres"])
    assert offres == [] and "robots.txt" in journal
    assert site.demandes == ["https://acme.fr/robots.txt", "https://panne.fr/robots.txt"]


def test_regles_robots_txt():
    r = bot.Robots("User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nCrawl-delay: 5\nDisallow: /*?page=\n"
                   "Disallow: /prive\nAllow: /prive/offres$")
    assert r.pause == 5 and r.autorise("https://a.fr/offres") and not r.autorise("https://a.fr/offres?page=2")
    assert not r.autorise("https://a.fr/prive/x") and r.autorise("https://a.fr/prive/offres")


def test_s_arrete_si_le_site_refuse(monkeypatch):
    liens = "".join(f'<a href="/offre/{i}">Offre</a>' for i in range(5))
    site = _FauxSite(monkeypatch, {"https://acme.fr/offres": (200, liens), "https://acme.fr/offre/0": (403, ""),
                                   "https://captcha.fr/offres": (200, "Verify you are human"),
                                   "https://ok.fr/offres": (200, _annonce())})
    offres, journal = _chercher(["https://acme.fr/offres", "https://acme.fr/autres", "https://captcha.fr/offres",
                                 "https://ok.fr/offres"])
    assert len(offres) == 1 and "erreur 403" in journal and "CAPTCHA" in journal  # les autres sites continuent
    assert "https://acme.fr/offre/1" not in site.demandes and "https://acme.fr/autres" not in site.demandes


def test_jamais_linkedin(monkeypatch):
    site = _FauxSite(monkeypatch, {"https://acme.fr/offres": (302, "https://www.linkedin.com/jobs")})
    _chercher(["https://fr.linkedin.com/jobs", "https://acme.fr/offres"])
    assert not any("linkedin" in u for u in site.demandes)
    with pytest.raises(ValueError, match="LinkedIn"):
        bot.adresses("linkedin.com/jobs")


def test_adresses():
    with pytest.raises(ValueError, match="pas une adresse"):
        bot.adresses("mairie de Bobigny")
    assert bot.adresses(" acme.fr/offres \n\nhttps://acme.fr/offres") == ["https://acme.fr/offres"]


def test_limite_de_pages_et_arret(monkeypatch):
    liens = "".join(f'<a href="/offre/{i}">Offre</a>' for i in range(50))
    site = _FauxSite(monkeypatch, {f"https://{s}.fr/offres": (200, liens) for s in "ab"})
    _chercher(["https://a.fr/offres", "https://b.fr/offres"], max_pages=10)
    pages = [u for u in site.demandes if "robots" not in u]
    assert len(pages) == 10 and sum("a.fr" in u for u in pages) == 5  # partagées entre les deux sites
    site.demandes.clear()
    _chercher(["https://a.fr/offres"], stop=lambda: True)
    assert site.demandes == []


def test_pause_entre_deux_pages(monkeypatch):
    horloge = [0.0]
    monkeypatch.setattr(bot.time, "monotonic", lambda: horloge[0])
    monkeypatch.setattr(bot.time, "sleep", lambda s: horloge.__setitem__(0, horloge[0] + s))
    _FauxSite(monkeypatch, {"https://a.fr/offres": (200, '<a href="/offre/1">Offre</a>')})
    bot.rechercher(["https://a.fr/offres"], "accueil", journal=lambda m: None)
    assert horloge[0] == 2 * bot.PAUSE_S  # robots.txt, page, offre : deux pauses


def test_offres_anciennes_et_champs_etranges(monkeypatch):
    _FauxSite(monkeypatch, {"https://acme.fr/o": (200, _annonce(datePosted="2020-01-01") + _annonce(
        validThrough="2020-01-01") + _annonce(hiringOrganization="Mairie", jobLocation=[], employmentType=None,
                                              baseSalary="12,50 € / heure", datePosted="hier", url=None))})
    offres, journal = _chercher(["https://acme.fr/o"])
    assert [(o.entreprise, o.contrat, o.lieu, o.date_publication) for o in offres] == [("Mairie", "Autre", "", "")]
    assert offres[0].salaire_min == round(12.5 * 1607) and "Autre" in journal
    for x in (None, [], {}, "texte", 3, [{}]):  # aucune forme inattendue ne doit planter
        assert bot._convertir({"title": "x", "jobLocation": x, "hiringOrganization": x, "baseSalary": x, "url": x,
                               "employmentType": x, "description": x, "applicationContact": x, "datePosted": x},
                              "https://a.fr")


def test_ouvre_les_fiches_avant_les_menus():
    page = bot._Page('<a href="/espace-emploi/">Menu</a><a href="/offres/page/2/">2</a><a href="/offre/77889">Voir</a>'
                     '<a href="/offre/agent-d-accueil-ref-12">Voir</a>')
    assert bot._liens_offres(page, "https://a.fr/offres", ["agent d'accueil"]) == [
        "https://a.fr/offre/agent-d-accueil-ref-12", "https://a.fr/offre/77889", "https://a.fr/espace-emploi/",
        "https://a.fr/offres/page/2/"]


def test_format_choisir_le_service_public():
    """Forme réellement publiée par choisirleservicepublic.gouv.fr."""
    o, france = bot._convertir({
        "@type": "JobPosting", "title": "Agent &amp; accueil", "hiringOrganization": "CNRS", "Description": "\nMissions",
        "jobLocation": {"address": {"addressLocality": "Paris (75), France", "postalCode": "Paris (75)",
                                    "addressCountry": "France"}},
        "baseSalary": "\nA partir de 3131&euro; bruts mensuels\n € brut/an"}, "https://a.fr/o")
    assert france and (o.titre, o.lieu, o.description) == ("Agent & accueil", "Paris (75)", "Missions")
    assert o.salaire_min == 3131 * 12


def test_recherche_avec_le_bot_seul(monkeypatch):
    vu = []
    offre = Offre(source="Bot", source_id="1", titre="a", contrat="CDI")
    monkeypatch.setattr(bot, "rechercher", lambda urls, mots, **k: vu.append((urls, mots, k["jours_max"])) or [offre])
    r = dict(config.DEFAULTS, mots_cles="accueil ; secrétaire", bot_urls=["https://acme.fr"], csp_site=False,
             meteojob_site=False, entreprises=[])
    assert [o.titre for o in recherche.lancer(r, journal=lambda m: None, jours_max=3)] == ["a"]
    assert vu == [(["https://acme.fr"], "accueil ; secrétaire", 3)]  # un seul passage pour tous les mots-clés
    with pytest.raises(ValueError, match="Aucune source"):
        recherche.lancer(dict(r, bot_urls=[]), journal=lambda m: None)
