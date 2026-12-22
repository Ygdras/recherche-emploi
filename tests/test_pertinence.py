"""Tests de la pertinence CV / offre et de l'avis de l'IA (sans Internet). Lancer : python -m pytest"""
import json
import os
import tempfile
from types import SimpleNamespace as N

os.environ.setdefault("RECHERCHE_EMPLOI_DIR", tempfile.mkdtemp())

import pytest

from rechercheemploi import config, pertinence, recherche, reclassement_ia
from rechercheemploi.models import Offre

CV = """Marie Exemple - Agente d'accueil
Expérience : Hôtesse d'accueil (2021-2025), Mairie de Bondy : accueil physique et téléphonique, standard,
gestion du courrier, prise de rendez-vous. Employée administrative (2019-2021) : saisie, classement, archivage.
Outils : Excel, Word, Outlook. Formation : BTS Support à l'action managériale. Langues : anglais courant."""


def _o(titre, desc="", source="Adzuna", ident=None, score=0.0):
    return Offre(source, ident or titre, titre, description=desc, score=score)


@pytest.fixture(autouse=True)
def _dictionnaire_seul(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)  # pas de dictionnaire personnel venant d'ailleurs
    pertinence.recharger()
    yield
    pertinence.recharger()


def test_racines_feminin_pluriel():
    for a, b in [("Assistante administrative", "assistants administratifs"), ("Serveuse", "serveur"),
                 ("Chargée d'accueil", "chargé d'accueil"), ("Directrice", "directeur"),
                 ("Infirmière", "infirmier"), ("Agent(e) H/F", "AGENT"), ("Employée", "employé")]:
        assert pertinence.racines(a) == pertinence.racines(b), (a, b)


def test_profil_du_cv():
    p = pertinence.profil(CV, "")
    assert p.metiers[0] == "agent d'accueil" and "assistant administratif" in p.metiers
    assert {"accueil du public", "standard téléphonique", "gestion du courrier", "saisie de données",
            "classement et archivage", "gestion d'agenda"} <= p.competences
    assert {"Excel", "Word", "Outlook"} <= p.outils and p.langues == {"Anglais"}
    assert "BTS / DUT / Bac+2" in p.diplomes and p.niveau == 5
    assert pertinence.termes_proposes(CV).startswith("agent d'accueil; assistant administratif")
    assert pertinence.termes_proposes("Je suis astronaute.") == ""


def test_score_absolu_et_explications():
    p = pertinence.profil(CV, "agent d'accueil")
    bonne = _o("Hôtesse d'accueil H/F", "Accueil physique, standard téléphonique, gestion du courrier. Maîtrise "
                                       "d'Excel. Anglais apprécié. Niveau Bac exigé.")
    synonyme = _o("Standardiste (F/H)", "Accueil téléphonique et orientation des appels.")
    voisine = _o("Agent de sécurité SSIAP", "Rondes, sécurité incendie, contrôle d'accès. SSIAP 1 exigé.")
    loin = _o("Développeur Java senior", "Java, SQL, microservices. Master informatique.")
    pertinence.evaluer(p, [bonne, synonyme, voisine, loin])
    assert bonne.score >= 85 and synonyme.score >= 65
    assert voisine.score < 35 and loin.score < 20
    assert "intitulé proche de « agent d'accueil »" in bonne.pourquoi and "Excel" in bonne.pourquoi
    assert "Bac" in bonne.mots_communs                         # BTS : un diplôme plus élevé convient
    assert set(loin.manquantes) >= {"Java", "SQL", "Master / Bac+5"} and "sécurité" in voisine.manquantes
    seule = _o("Hôtesse d'accueil H/F", bonne.description)
    pertinence.evaluer(p, [seule])                             # le score ne dépend pas des autres offres
    assert seule.score == bonne.score


def test_intitule_compte_plus_que_le_reste():
    p = pertinence.profil(CV, "")
    titre_seul = _o("Employé administratif", "")
    competences_seules = _o("Vendeur en boulangerie", "Accueil des clients, encaissement, Excel, standard, courrier.")
    pertinence.evaluer(p, [titre_seul, competences_seules])
    assert titre_seul.score > competences_seules.score


def test_sans_cv_le_score_vient_des_mots_cles():
    p = pertinence.profil("", "secrétaire médicale")
    o, autre = _o("Secrétaire médical (H/F)"), _o("Secrétaire comptable")
    pertinence.evaluer(p, [o, autre])
    assert o.score == 100 and 30 <= autre.score < 100 and "pas de CV" in o.pourquoi


def test_mots_exclus_et_offres_ecartees():
    assert pertinence.mot_exclu("Assistante commerciale H/F", "commercial, nuit") == "commercial"
    assert pertinence.mot_exclu("Veilleur de nuit", "commercial; nuit") == "nuit"
    assert pertinence.mot_exclu("Agent d'accueil", "commercial; nuit") == ""
    assert pertinence.mot_exclu("Employé de commerce", "commercial") == ""   # le mot, pas un mot voisin
    o = _o("Agent d'accueil", score=35)
    assert "sous le minimum" in pertinence.ecartee(o, 40) and pertinence.ecartee(o, 30) == ""
    o.ia_pertinent, o.ia_raison = True, "accueil au cœur du poste"
    assert pertinence.ecartee(o, 40) == ""                     # l'IA l'a repêchée
    o.ia_pertinent = False
    assert "écartée par l'IA (accueil au cœur du poste)" == pertinence.ecartee(o, 20)
    assert "mot exclu" in pertinence.ecartee(_o("Commercial terrain", score=90), 40, "commercial")


def test_dictionnaire_personnel(tmp_path):
    f = pertinence.creer_fichier_personnel()
    assert f.parent == tmp_path and "metiers" in json.loads(f.read_text(encoding="utf-8"))
    p = pertinence.profil("", "agent de tri")
    o = _o("Trieur postal")
    pertinence.evaluer(p, [o])
    assert o.score < 50
    d = json.loads(f.read_text(encoding="utf-8"))
    d["metiers"].append(["agent de tri", "trieur postal"])
    d["competences"]["tri postal"] = ["tri postal"]
    f.write_text(json.dumps(d), encoding="utf-8")
    pertinence.recharger()
    pertinence.evaluer(pertinence.profil("", "agent de tri"), [o])
    assert o.score == 100 and "agent d'accueil" in [g[0] for g in pertinence.dictionnaire()["metiers"]]
    f.write_text("{ mal écrit", encoding="utf-8")
    pertinence.recharger()
    assert pertinence.dictionnaire()["metiers"]                # fichier abîmé : celui du programme suffit


def test_dictionnaire_bien_ecrit():
    """Aucune variante ne perd un mot important en chemin (« niveau 3 » deviendrait « niveau », vrai partout)."""
    d = pertinence.dictionnaire()
    variantes = [v for g in d["metiers"] for v in g] + d["mots_generiques"]
    variantes += [v for cat in ("competences", "outils", "langues") for vs in d[cat].values() for v in vs]
    variantes += [v for x in d["diplomes"].values() for v in x["variantes"]]
    for v in variantes:
        mots = [m for m in pertinence.normaliser(v).split() if m not in pertinence._VIDES]
        assert mots and len(pertinence.racines(v)) == len(mots), v


def test_diplomes_et_bac_plus():
    p = pertinence.profil("Licence professionnelle gestion. Excel.", "")
    a, b, c = _o("Assistant", "Niveau Bac exigé"), _o("Assistant", "Bac + 5 exigé"), _o("Assistant", "CAP ou BEP")
    pertinence.evaluer(p, [a, b, c])
    assert (a.mots_communs, a.manquantes) == (["Bac"], [])
    assert b.manquantes == ["Master / Bac+5"] and c.mots_communs == ["CAP / BEP"]


# ------------------------------------------------------------------ IA
class _FauxClient:
    def __init__(self, reponses):
        self.reponses, self.demandes = list(reponses), []
        self.beta = N(messages=N(create=self.create))

    def create(self, **k):
        self.demandes.append(k)
        r = self.reponses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _reponse(avis, stop="end_turn"):
    return N(stop_reason=stop, usage=N(input_tokens=5000, output_tokens=1000),
             content=[N(type="thinking", thinking=""), N(type="text", text=json.dumps({"avis": avis}))])


def test_ia_zone_grise_plafond_et_cout():
    offres = [_o(f"Offre {i}", score=s) for i, s in enumerate([90, 45, 38, 30, 20, 41] + [33] * 20)]
    r = {**config.DEFAULTS, "seuil_pertinence": 40, "ia_appels_max": 2, "mots_cles": "accueil"}
    client = _FauxClient([_reponse([{"id": "0", "pertinente": False, "raison": "métier différent"},
                                    {"id": "1", "pertinente": True, "raison": "accueil au cœur du poste"},
                                    {"id": "99", "pertinente": True, "raison": "id inconnu"}]),
                          _reponse([])])
    journal = []
    cout = reclassement_ia.reclasser(offres, r, CV, journal=journal.append, client=client)
    assert len(client.demandes) == 2                            # plafond : 2 appels pour 24 offres en zone grise
    d = client.demandes[0]
    assert d["model"] == "claude-opus-5-5" and d["fallbacks"] == "default"
    assert d["output_config"]["format"]["type"] == "json_schema" and d["output_config"]["effort"] == "low"
    assert "Offre 0" not in d["messages"][0]["content"] and "Offre 4" not in d["messages"][0]["content"]
    proche = sorted([o for o in offres if 25 <= o.score < 50], key=lambda o: abs(o.score - 40))
    assert proche[0].ia_pertinent is False and proche[0].ia_raison == "métier différent"
    assert proche[1].ia_pertinent is True
    assert cout == pytest.approx(2 * (5000 * 4 + 1000 * 20) / 1e6)
    texte = "\n".join(journal)
    assert "coût estimé 0.08 $" in texte and "4 offre(s) proches du seuil sans avis" in texte


def test_ia_erreurs_et_refus():
    offres = [_o(f"Offre {i}", score=38) for i in range(15)]
    r = {**config.DEFAULTS, "ia_appels_max": 3}
    journal = []
    reclassement_ia.reclasser(offres, r, CV, journal=journal.append,
                              client=_FauxClient([_reponse([], stop="refusal"), ValueError("panne")]))
    assert all(o.ia_pertinent is None for o in offres)
    assert "pas de réponse exploitable" in journal[1] and "✖ IA" in journal[2]
    assert reclassement_ia.reclasser(offres, {**r, "anthropic_api_key": ""}, CV) == 0.0  # sans clé : rien


def test_recherche_avec_cv_et_ia(monkeypatch, tmp_path):
    cv_f = tmp_path / "cv.txt"
    cv_f.write_text(CV, encoding="utf-8")
    vus = {}

    def adzuna(app_id, cle, terme, *a, **k):
        vus.setdefault("termes", []).append(terme)
        return [Offre("Adzuna", terme, f"Hôtesse d'accueil {terme}", contrat="CDI"),
                Offre("Adzuna", "x" + terme, "Commercial terrain", contrat="CDI")]
    monkeypatch.setattr(recherche.adzuna, "rechercher", adzuna)
    monkeypatch.setattr(recherche.geo, "geocoder", lambda a: None)
    monkeypatch.setattr(recherche.reclassement_ia, "reclasser",
                        lambda offres, r, cv, **k: vus.update(ia=[o.cle for o in offres if o.ia_pertinent is None]))
    r = {**config.DEFAULTS, "mots_cles": "", "cv_path": str(cv_f), "adzuna_app_id": "a", "adzuna_app_key": "b",
         "anthropic_api_key": "k", "mots_exclus": "commercial"}
    journal = []
    offres = recherche.lancer(r, journal=journal.append, avis_ia={"Adzuna:agent d'accueil": (True, "déjà vu")})
    assert vus["termes"][:2] == ["agent d'accueil", "assistant administratif"]
    assert "Pas de mots-clés : recherche avec les métiers du CV" in journal[0]
    assert offres[0].titre.startswith("Hôtesse") and offres[0].score >= 60
    assert next(o for o in offres if o.cle == "Adzuna:agent d'accueil").ia_raison == "déjà vu"
    assert "Adzuna:agent d'accueil" not in vus["ia"]
    assert any("écartée(s)" in m for m in journal)
    vus.clear()
    recherche.lancer({**r, "ia_reclasser": False, "mots_cles": "secrétaire"}, journal=lambda m: None)
    assert "ia" not in vus
    with pytest.raises(ValueError, match="au moins un métier"):
        recherche.lancer({**r, "cv_path": ""}, journal=lambda m: None)


def test_recalcul_garde_les_avis():
    o = _o("Agent d'accueil")
    o.ia_pertinent, o.ia_raison = False, "trop loin"
    recherche.recalculer({**config.DEFAULTS, "mots_cles": "agent d'accueil"}, [o])
    assert o.score == 100 and o.ia_pertinent is False
