"""Tests des sources Meteojob et Service public, et des sources en parallèle (sans Internet, offres inventées)."""
import json
import os
import tempfile
import threading
from datetime import date, timedelta
from types import SimpleNamespace

os.environ.setdefault("RECHERCHE_EMPLOI_DIR", tempfile.mkdtemp())

import pytest

from rechercheemploi import config, recherche
from rechercheemploi.models import Offre
from rechercheemploi.sources import bot, choisir_service_public as csp, meteojob
from rechercheemploi.stockage import Stockage

HIER = date.today() - timedelta(days=1)
DEPART = {"lat": 48.9, "lon": 2.44, "insee": "93008", "ville": "Bobigny"}


@pytest.fixture
def site(monkeypatch, tmp_path):
    """Faux Internet : {adresse: (code, contenu)}."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    s = SimpleNamespace(pages={}, demandes=[])

    def get(url, **k):
        s.demandes.append(url)
        code, texte = s.pages.get(url, (404, ""))
        return SimpleNamespace(status_code=code, content=texte.encode(), text=texte, headers={"Content-Type": "text/html"})
    monkeypatch.setattr(bot.requests, "get", get)
    monkeypatch.setattr(csp.geo, "departements_autour", lambda d, r: ["93"])
    monkeypatch.setattr(csp.geo, "commune", lambda v, d: {"lat": 48.95, "lon": 2.33})
    return s


# ------------------------------------------------------------------ Meteojob
def _annonce(ident, titre, **plus):
    return {"id": ident, "title": titre, "publicationDate": f"{HIER}T08:00:00Z", "company": {"name": "Atelier Fictif"},
            "locations": [{"name": "Bobigny (93)", "lat": 48.9, "lon": 2.44}], "contractTypes": ["CDI"],
            "description": "<p>Saisie &amp; accueil</p>", "profileDescription": "<p>Excel</p>",
            "salary": {"currency": "EUR", "from": 2000, "to": 2200, "period": "MONTH"},
            "labels": {"salary": {"value": "2\u00a0000 € - 2\u00a0200 € par mois"}}, **plus}


def _page_meteojob(*annonces):
    etat = {"assets": {}, "recherche": {"content": list(annonces)}}
    return f'<html><script id="candidate-front-state" type="application/json">{json.dumps(etat)}</script></html>'


ROBOTS_MJ = "User-agent: *\nDisallow: /*?\nAllow: /jobs?*\n"
URL_MJ = "https://www.meteojob.com/jobs?what=secr%C3%A9taire&where=Bobigny+%2893%29"


def test_meteojob(site):
    vieille = _annonce("3", "Ancienne", publicationDate="2020-01-01T00:00:00Z")
    bidon = _annonce("2", "Secrétaire", contractTypes=["INTERIM"], anonymous=True,
                     salary={"currency": "EUR", "from": 1, "to": 1, "period": "HOUR"})
    site.pages = {"https://www.meteojob.com/robots.txt": (200, ROBOTS_MJ),
                  URL_MJ: (200, _page_meteojob(_annonce("1", "Secrétaire H/F"), bidon, vieille))}
    a, b = meteojob.rechercher("secrétaire", DEPART, journal=lambda m: None, pause=0)
    assert (a.titre, a.entreprise, a.lieu, a.contrat, a.lat) == ("Secrétaire H/F", "Atelier Fictif", "Bobigny (93)", "CDI", 48.9)
    assert (a.salaire_min, a.salaire_max) == (24000, 26400) and a.description == "Saisie & accueil\n\nExcel"
    assert a.url == "https://www.meteojob.com/jobs/1" and a.date_publication == HIER.isoformat()
    assert b.contrat == "Intérim" and b.entreprise == "" and b.salaire_min is None  # « 1 € par heure » ignoré
    assert len(site.demandes) == 2  # robots.txt et une seule page


def test_meteojob_refus_et_interdiction(site):
    messages = []
    site.pages = {"https://www.meteojob.com/robots.txt": (200, "User-agent: *\nDisallow: /jobs"), URL_MJ: (200, "x")}
    assert meteojob.rechercher("secrétaire", DEPART, journal=messages.append, pause=0) == []
    assert URL_MJ not in site.demandes and "robots.txt" in messages[0]
    site.pages = {"https://www.meteojob.com/robots.txt": (200, ROBOTS_MJ), URL_MJ: (403, "")}
    site.demandes.clear()
    assert meteojob.rechercher("secrétaire; comptable", DEPART, journal=messages.append, pause=0) == []
    assert len(site.demandes) == 2 and any("403" in m for m in messages)  # arrêt au premier refus
    assert meteojob.rechercher("secrétaire", None, journal=messages.append) == [] and "adresse" in messages[-1]


# ------------------------------------------------------------------ Service public
def _carte(url, titre, quand):
    return (f'<div class="fr-card fr-card--offer"><h3><a href="{url}" class="x">\n {titre} </a></h3>'
            f'<li>En ligne depuis le {quand} </li></div>')


def _fiche(titre, ville, description="Accueil du public", plus=""):
    job = {"@type": "JobPosting", "title": titre, "hiringOrganization": "Communes", "datePosted": HIER.strftime("%d/%m/%Y"),
           "Description": description}
    return (f'<script type="application/ld+json">{json.dumps(job)}</script><ul><li>Localisation : </li><li>{ville}</li></ul>'
            f"<h3>Nature de l’emploi</h3><p>Emploi ouvert aux titulaires et aux contractuels</p>{plus}")


def test_service_public(site):
    s = csp.SITE
    f1, f2, f3 = (f"{s}/offre-emploi/poste-{i}-reference-O{i}/" for i in (1, 2, 3))
    liste = f"{s}/nos-offres/filtres/mot-cles/secr%C3%A9taire/localisation/286/"
    site.pages = {s + "/robots.txt": (200, "User-agent: *\nDisallow: /wp-admin/"),
                  liste: (200, _carte(f1, "Secrétaire de mairie", "21 décembre 2099") + _carte(f2, "Plombier", "1er mai 2099")
                          + _carte(f3, "Secrétaire", "3 mars 2020")),
                  f1: (200, _fiche("Secrétaire de mairie", "Villefictive", plus="<h3>Durée du contrat</h3><p>1 an</p>"))}
    messages = []
    (o,) = csp.rechercher("secrétaire", DEPART, journal=messages.append, pause=0)
    assert (o.source_id, o.lieu, o.lat, o.contrat) == ("O1", "93 - Villefictive", 48.95, "CDD")
    assert o.contrat_detail == "1 an (emploi ouvert aux titulaires et aux contractuels)"
    assert o.date_publication == HIER.isoformat() and o.description == "Accueil du public"
    assert f2 not in site.demandes and f3 not in site.demandes  # sans rapport, ou trop ancienne : fiche pas ouverte
    csp.rechercher("secrétaire", DEPART, journal=messages.append, pause=0)
    assert site.demandes.count(f1) == 1 and "1 fiches déjà lues" in messages[-1]


def test_service_public_dates_et_departements():
    assert csp._date("1er août 2026") == "2026-08-01" and csp._date("21/12/2026") == "2026-12-21" and csp._date("hier") == ""
    assert len(csp._LIEUX) == 101 and len(set(csp._LIEUX.values())) == 101


# ------------------------------------------------------------------ sources en même temps
def test_sources_en_parallele(monkeypatch):
    rendez_vous = threading.Barrier(2, timeout=5)  # ne passe que si les deux sources tournent ensemble

    def lente(*a, **k):
        rendez_vous.wait()
        return [Offre("Service public", "1", "Secrétaire A", contrat="CDI")]

    def rapide(*a, **k):
        rendez_vous.wait()
        k["journal"]("  2 offres")
        return [Offre("Meteojob", "2", "Secrétaire B", contrat="CDI")]

    def panne(*a, **k):
        raise KeyError("x")
    monkeypatch.setattr(recherche.choisir_service_public, "rechercher", lente)
    monkeypatch.setattr(recherche.meteojob, "rechercher", rapide)
    monkeypatch.setattr(recherche.bot, "rechercher", panne)
    messages = []
    r = {**config.DEFAULTS, "mots_cles": "secrétaire", "bot_urls": ["https://exemple.fr"], "entreprises": []}
    assert {o.titre for o in recherche.lancer(r, journal=messages.append)} == {"Secrétaire A", "Secrétaire B"}
    assert "[Meteojob] 2 offres" in messages and any(m.startswith("[Bot] ✖") for m in messages)


def test_masquer_puis_reafficher(tmp_path):
    base = Stockage(tmp_path / "t.sqlite")
    o = Offre("T", "1", "Poste")
    base.enregistrer([o])
    base.maj(o.cle, masquee=1)
    assert base.lister() == [] and base.lister(avec_masquees=True)[0]["masquee"] == 1
    base.enregistrer([o])  # revue par une nouvelle recherche : reste masquée
    assert base.lister() == []
    base.maj(o.cle, masquee=0)
    assert len(base.lister()) == 1
