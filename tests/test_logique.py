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
    from rechercheemploi import pertinence
    p = pertinence.profil("Assistant administratif, accueil, saisie de données, Excel, Word", "assistant administratif")
    pertinence.evaluer(p, offres)
    assert offres[0].score >= 70 and offres[1].score < 30
    assert "Excel" in offres[0].mots_communs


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
    lignes[0]["offre"].pourquoi, lignes[0]["offre"].manquantes = "intitulé proche de « x »", ["Excel"]
    lignes[0]["offre"].ia_pertinent, lignes[0]["offre"].ia_raison = False, "autre métier"
    lignes[1]["ecartee"] = "pertinence 10 sous le minimum (40)"
    excel.exporter(lignes, str(tmp_path / "o.xlsx"))
    from openpyxl import load_workbook
    ws = load_workbook(tmp_path / "o.xlsx").active
    entetes = [c.value for c in ws[1]]
    assert entetes[:3] == ["Score", "Titre", "Pourquoi"]
    assert ws.cell(2, 3).value == "intitulé proche de « x » ; absent du CV : Excel ; IA : ne correspond pas (autre métier)"
    assert ws.cell(3, 3).value.startswith("Écartée : pertinence 10")
    assert ws.cell(2, entetes.index("Lien") + 1).hyperlink is not None or ws.cell(2, entetes.index("Lien") + 1).value is None


def test_recherche_automatique_repere_les_nouvelles(monkeypatch, tmp_path):
    from rechercheemploi import automatique
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    base = Stockage(tmp_path / "t.sqlite")
    base.enregistrer([_o("Ancienne")])
    offres = [_o("Nouvelle"), _o("Ancienne"), _o("Hors sujet"), _o("Commercial terrain")]
    for o, s in zip(offres, (80, 90, 20, 95)):
        o.score = s
    monkeypatch.setattr(recherche, "lancer", lambda r, journal=print, stop=None, **k: offres)
    resume = automatique.executer({**config.DEFAULTS, "mots_exclus": "commercial"}, base)
    assert [n["titre"] for n in resume["nouvelles"]] == ["Nouvelle"]   # ni la peu pertinente, ni le mot exclu
    assert automatique.dernier_resume()["retenues"] == 2 and resume["ecartees"] == 2
    texte = automatique.texte_resume(automatique.dernier_resume())
    assert "1 nouvelle" in texte and "2 écartée(s)" in texte
    assert len(base.lister()) == 4                                     # enregistrées quand même, juste masquées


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


class _FausseReponse:
    def __init__(self, code=200, n=50):
        self.status_code, self.ok, self._n = code, code == 200, n

    def json(self):
        return {"count": 1234, "results": [{"id": i, "title": f"Poste {i}"} for i in range(self._n)]}


def test_quota_adzuna(monkeypatch, tmp_path):
    from datetime import datetime, timedelta
    from rechercheemploi.sources import adzuna
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    heure = [datetime(2026, 12, 18, 10, 0)]
    q = adzuna.Quota({"adzuna_limite_jour": 3}, maintenant=lambda: heure[0])
    for _ in range(3):
        q.noter()
    assert q.utilises()["jour"] == 3 and q.restant() == 0
    heure[0] += timedelta(days=1)  # le lendemain, le quota du jour repart
    assert q.restants()["jour"] == 3 and q.utilises()["mois"] == 3
    assert "aujourd'hui 0 / 3" in q.texte()


def test_recherche_adzuna_econome(monkeypatch, tmp_path):
    from rechercheemploi.sources import adzuna
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    appels = []

    def get(url, params, timeout):
        appels.append(dict(params))
        return _FausseReponse()
    monkeypatch.setattr(adzuna.requests, "get", get)
    offres = adzuna.rechercher("id", "cle", "accueil", "Bobigny", 20, jours_max=3, pause=0)
    assert len(appels) == adzuna.PAGES_MAX and len(offres) == 100
    assert appels[0]["max_days_old"] == 3 and appels[0]["sort_by"] == "date"
    assert adzuna.Quota().utilises()["jour"] == 2


def test_recherche_adzuna_quota_et_refus(monkeypatch, tmp_path):
    from rechercheemploi.sources import adzuna
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(adzuna.requests, "get", lambda url, params, timeout: _FausseReponse())
    messages = []
    q = adzuna.Quota({"adzuna_limite_jour": 1})
    offres = adzuna.rechercher("id", "cle", "accueil", quota=q, journal=messages.append, pause=0)
    assert len(offres) == 50 and "Quota Adzuna atteint" in messages[0]  # 1 seul appel autorisé
    # 429 : arrêt propre ; 400 : nouvel essai sans les paramètres d'économie
    monkeypatch.setattr(adzuna.requests, "get", lambda url, params, timeout: _FausseReponse(429))
    assert adzuna.rechercher("id", "cle", "x", journal=messages.append, pause=0) == []
    vus = []

    def get400(url, params, timeout):
        vus.append(dict(params))
        return _FausseReponse(400 if "sort_by" in params else 200, n=3)
    monkeypatch.setattr(adzuna.requests, "get", get400)
    assert len(adzuna.rechercher("id", "cle", "x", pause=0)) == 3 and "sort_by" not in vus[-1]


def test_recherche_du_matin_seulement_nouveautes(monkeypatch, tmp_path):
    from rechercheemploi import automatique
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    vu = {}
    monkeypatch.setattr(recherche, "lancer", lambda r, journal=print, **k: vu.update(k) or [])
    automatique.executer(dict(config.DEFAULTS), Stockage(tmp_path / "t.sqlite"))
    assert vu["jours_max"] == 3
