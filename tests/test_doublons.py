"""Fusion des doublons entre sources (sans Internet). Lancer : python -m pytest"""
from rechercheemploi.models import Offre
from rechercheemploi.recherche import fusionner_doublons


def _o(source, titre, entreprise="", lieu="", **k):
    return Offre(source, f"{source}-{titre}-{lieu}", titre, entreprise=entreprise, lieu=lieu, **k)


def test_meme_offre_sur_trois_sources():
    adzuna = _o("Adzuna", "Agent d'accueil H/F", "Mairie de Bondy", "Bondy, Seine-Saint-Denis",
                description="Accueil du public. " * 40, salaire_min=24000, salaire_max=26000, contrat="CDD")
    site = _o("France Travail (site)", "AGENT D'ACCUEIL (F/H)", "MAIRIE DE BONDY", "93 - Bondy",
              description="Accueil...", date_publication="2026-12-20", contrat="CDD", contrat_detail="Temps plein")
    bot = _o("Bot", "Agent(e) d'accueil", "Mairie de Bondy", "93140 Bondy", email_contact="rh@exemple.fr",
             lat=48.9, lon=2.48)
    res, n = fusionner_doublons([site, adzuna, bot])
    assert n == 2 and len(res) == 1
    o = res[0]
    assert o.source == "Adzuna"                                       # la description la plus complète
    assert (o.date_publication, o.contrat_detail, o.email_contact, o.lat) == ("2026-12-20", "Temps plein",
                                                                             "rh@exemple.fr", 48.9)
    assert o.salaire_min == 24000


def test_pas_de_fusion_abusive():
    offres = [
        _o("Adzuna", "Agent d'accueil", "Mairie de Bondy", "Bondy"),
        _o("Bot", "Agent d'accueil", "Mairie de Bondy", "Pantin"),          # autre ville
        _o("Bot", "Agent d'accueil", "Hôpital Avicenne", "Bondy"),         # autre entreprise
        _o("Bot", "Agent de sécurité", "Mairie de Bondy", "Bondy"),        # autre poste
        _o("Adzuna", "Agent d'accueil", "", ""),                           # trop peu d'informations
        _o("Bot", "Agent d'accueil", "", "")]
    res, n = fusionner_doublons(offres)
    assert n == 1 and len(res) == 5


def test_entreprise_absente_mais_meme_ville_et_formes_juridiques():
    a = _o("France Travail (site)", "Assistant administratif H/F", "", "93 - Pantin")
    b = _o("Adzuna", "Assistant administratif", "EXEMPLE SAS", "Pantin, Seine-Saint-Denis", description="Texte long")
    c = _o("Bot", "Assistant administratif", "Exemple", "Paris 15e")
    d = _o("Adzuna", "Assistant administratif", "Exemple SARL", "75015 Paris", salaire_min=25000)
    res, n = fusionner_doublons([a, b, c, d])
    assert n == 2 and {o.source for o in res} == {"Adzuna"} and res[0].entreprise == "EXEMPLE SAS"
