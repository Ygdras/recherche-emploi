"""Tests de la logique (sans Internet). Lancer : python -m pytest"""
import os
import tempfile

os.environ.setdefault("RECHERCHE_EMPLOI_DIR", tempfile.mkdtemp())

from rechercheemploi import salaire, config, cv, recherche, excel
from rechercheemploi.models import Offre
from rechercheemploi.sources import linkedin, francetravail
from rechercheemploi.stockage import Stockage


def test_salaire_mensuel():
    assert salaire.annuel("Mensuel de 2000.00 Euros à 2500.00 Euros sur 12 mois") == (24000, 30000)
    assert salaire.annuel("Mensuel de 1900.00 Euros sur 13 mois") == (24700, 24700)


def test_salaire_annuel_horaire():
    assert salaire.annuel("Annuel de 30 000 Euros à 35 000 Euros") == (30000, 35000)
    assert salaire.annuel("Horaire de 12.31 Euros") == (round(12.31 * 1607),) * 2
    assert salaire.annuel("32k-38k €") == (32000, 38000)
    assert salaire.annuel("") == (None, None)


def _o(titre, smin=None, smax=None, contrat="CDI", desc=""):
    return Offre(source="T", source_id=titre, titre=titre, contrat=contrat, salaire_min=smin,
                 salaire_max=smax, description=desc)


def test_filtre_smic_et_tranche():
    offres = [_o("bas", 18000, 19000), _o("smic", 22404, 22404), _o("haut", 40000, 45000), _o("inconnu")]
    r = dict(config.DEFAULTS, contrats=["CDI"], salaire_mode="Au moins le SMIC")
    assert [o.titre for o in recherche.filtrer(offres, r)] == ["smic", "haut", "inconnu"]
    r.update(salaire_mode="Tranche (min - max)", salaire_unite="€ brut / mois", salaire_min=1800,
             salaire_max=2500, garder_salaire_inconnu=False)
    assert [o.titre for o in recherche.filtrer(offres, r)] == ["smic"]
    r.update(salaire_mode="Minimum", salaire_unite="€ brut / an", salaire_min=35000)
    assert [o.titre for o in recherche.filtrer(offres, r)] == ["haut"]


def test_filtre_contrat():
    r = dict(config.DEFAULTS, contrats=["CDD"])
    assert [o.titre for o in recherche.filtrer([_o("a"), _o("b", contrat="CDD")], r)] == ["b"]


def test_score():
    offres = [_o("Assistant administratif", desc="saisie excel word accueil usagers dossiers"),
              _o("Développeur Java", desc="java spring microservices kubernetes")]
    cv.scorer("Assistant administratif, accueil, saisie de données, Excel, Word", "assistant administratif", offres)
    assert offres[0].score == 100 and offres[1].score < 30
    assert "excel" in offres[0].mots_communs


def test_linkedin_import():
    html = ('<a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trk=x">Assistant administratif</a>'
            '<a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trk=y">Voir l\'offre</a>'
            ' https://fr.linkedin.com/jobs/view/agent-accueil-chez-acme-3999999999')
    res = {o.source_id: o.titre for o in linkedin.depuis_texte(html)}
    assert res == {"4012345678": "Assistant administratif", "3999999999": "Offre LinkedIn 3999999999"}


def test_conversion_france_travail():
    o = francetravail.FranceTravail._convertir({
        "id": "123ABC", "intitule": "Agent d'accueil (H/F)", "typeContrat": "CDD",
        "lieuTravail": {"libelle": "93 - BOBIGNY", "latitude": 48.91, "longitude": 2.44},
        "entreprise": {"nom": "ACME"}, "salaire": {"libelle": "Mensuel de 1900.00 Euros sur 12 mois"},
        "contact": {"courriel": "rh@acme.fr"}, "dateCreation": "2026-12-01T10:00:00Z"})
    assert (o.contrat, o.salaire_min, o.email_contact, o.date_publication) == ("CDD", 22800, "rh@acme.fr", "2026-12-01")


def test_stockage_et_excel(tmp_path):
    base = Stockage(tmp_path / "t.sqlite")
    assert base.enregistrer([_o("x", 24000), _o("y")]) == 2
    assert base.enregistrer([_o("x", 25000)]) == 0
    base.maj("T:x", statut="Envoyée")
    lignes = base.lister()
    assert {d["cle"]: d["statut"] for d in lignes}["T:x"] == "Envoyée"
    excel.exporter(lignes, str(tmp_path / "o.xlsx"))
    assert (tmp_path / "o.xlsx").stat().st_size > 1000


def test_recherche_automatique_repere_les_nouvelles(monkeypatch, tmp_path):
    from rechercheemploi import automatique
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    base = Stockage(tmp_path / "t.sqlite")
    base.enregistrer([_o("Ancienne")])
    monkeypatch.setattr(recherche, "lancer", lambda r, journal=print, stop=None: [_o("Nouvelle"), _o("Ancienne")])
    resume = automatique.executer(dict(config.DEFAULTS), base)
    assert [n["titre"] for n in resume["nouvelles"]] == ["Nouvelle"]
    assert automatique.dernier_resume()["retenues"] == 2
    assert "1 nouvelle" in automatique.texte_resume(automatique.dernier_resume())


def test_recherche_automatique_consigne_les_erreurs(monkeypatch, tmp_path):
    from rechercheemploi import automatique
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)

    def panne(*a, **k):
        raise ValueError("Aucune source configurée")
    monkeypatch.setattr(recherche, "lancer", panne)
    resume = automatique.executer(dict(config.DEFAULTS), Stockage(tmp_path / "t.sqlite"))
    assert resume["erreur"] == "Aucune source configurée" and resume["nouvelles"] == []
    assert "ERREUR" in automatique.fichier_journal().read_text(encoding="utf-8")


def test_tache_planifiee():
    from rechercheemploi import automatique
    import pytest
    xml = automatique.xml_tache("7h05")
    assert "T07:05:00</StartBoundary>" in xml and "--auto" in xml and "<StartWhenAvailable>true" in xml
    with pytest.raises(ValueError):
        automatique.verifier_heure("25:00")


class _FauxClient:
    """Imite client.beta.messages.create sans réseau."""
    def __init__(self, stop="end_turn", texte="Madame, Monsieur,\n\nLettre."):
        from types import SimpleNamespace as N
        self.demande = None
        rep = N(stop_reason=stop, content=[N(type="thinking", thinking=""), N(type="text", text=texte)])

        def create(**k):
            self.demande = k
            return rep
        self.beta = N(messages=N(create=create))


def test_lettre_ia():
    from rechercheemploi import redaction_ia
    o = Offre(source="T", source_id="1", titre="Agent d'accueil", entreprise="Mairie", description="Accueil du public")
    c = _FauxClient()
    texte = redaction_ia.rediger(o, {"nom": "Camille", "telephone": "0600000000"}, "Expérience : accueil", client=c)
    assert texte.startswith("Madame") and "thinking" not in texte
    contenu = c.demande["messages"][0]["content"]
    assert "Mairie" in contenu and "Expérience : accueil" in contenu and "Camille" in contenu
    assert c.demande["model"] == "claude-opus-5-5" and c.demande["fallbacks"] == "default"


def test_lettre_ia_erreurs():
    from rechercheemploi import redaction_ia
    import pytest
    o = Offre(source="T", source_id="1", titre="Poste")
    with pytest.raises(redaction_ia.ErreurIA, match="clé Anthropic"):
        redaction_ia.rediger(o, {}, "")
    with pytest.raises(redaction_ia.ErreurIA, match="modèle habituel"):
        redaction_ia.rediger(o, {}, "", client=_FauxClient(stop="refusal"))


def test_liens_sans_compte():
    from rechercheemploi import liens
    u = liens.liens_recherche("agent d'accueil", "Saint-Denis", 25, "93066")
    assert set(u) == set(liens.SITES)
    assert "motsCles=agent+d%27accueil" in u["France Travail"] and "lieux=93066" in u["France Travail"]
    assert "l=Saint-Denis" in u["Indeed"] and "radius=25" in u["Indeed"]
    assert "keywords=agent%20d%27accueil" in u["LinkedIn"]
    sans_ville = liens.liens_recherche("comptable")
    assert "l=" not in sans_ville["Indeed"] and "radius" not in sans_ville["Indeed"]


def test_config_sans_profil_initial(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PROFIL_INITIAL", tmp_path / "absent.json")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "reglages.json")
    assert config.load() == config.DEFAULTS
