"""Tests de l'interface : fonctions sans fenêtre, puis la vraie fenêtre (ignorée s'il n'y a pas d'écran)."""
import os
import sqlite3
import tempfile

os.environ.setdefault("RECHERCHE_EMPLOI_DIR", tempfile.mkdtemp())

import pytest

from rechercheemploi import config
from rechercheemploi.models import Offre
from rechercheemploi.stockage import Stockage
from rechercheemploi.widgets import repartir


def test_resume_des_criteres_replies():
    r = dict(config.DEFAULTS)
    assert config.resume_criteres(r) == "Trajet 60 min max (voiture)"
    r.update(trajet_max_min=0, salaire_mode="Minimum", salaire_min=1900, garder_salaire_inconnu=False,
             mots_exclus="nuit; commercial")
    texte = config.resume_criteres(r).replace("\u00a0", " ")
    assert texte == ("Trajet sans limite (voiture) · au moins 1900 € / mois · salaire indiqué obligatoire · "
                     "sans « nuit », « commercial »")


def test_repartir_les_colonnes():
    assert repartir(300, {"a": 100, "b": 50}, {"a": 2, "b": 1}) == {"a": 200, "b": 100}
    assert repartir(80, {"a": 100, "b": 50}, {"a": 2, "b": 0}) == {"a": 100, "b": 50}  # jamais sous le minimum


def test_ancienne_base_sans_favoris(tmp_path):
    f = tmp_path / "t.sqlite"
    db = sqlite3.connect(f)
    db.execute("CREATE TABLE offres (cle TEXT PRIMARY KEY, data TEXT NOT NULL, ajoutee_le TEXT, en_ligne TEXT, "
               "verifiee_le TEXT, statut TEXT, candidature_le TEXT, relance_le TEXT, notes TEXT, masquee INTEGER)")
    db.execute("INSERT INTO offres(cle, data, statut, notes) VALUES "
               "('Manuel:1', '{\"source\":\"Manuel\",\"source_id\":\"1\",\"titre\":\"Agent\"}', 'Envoyée', 'ma note')")
    db.commit()
    db.close()
    base = Stockage(f)
    d = base.get("Manuel:1")
    assert (d["favori"], d["statut"], d["notes"]) == (0, "Envoyée", "ma note")
    base.maj("Manuel:1", favori=1)
    assert Stockage(f).get("Manuel:1")["favori"] == 1


@pytest.fixture
def app(monkeypatch, tmp_path):
    tk = pytest.importorskip("tkinter")
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("pas d'écran")
    from rechercheemploi import automatique, interface
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "reglages.json")
    monkeypatch.setattr(config, "DB_FILE", tmp_path / "offres.sqlite")
    monkeypatch.setattr(automatique, "est_planifiee", lambda: False)
    monkeypatch.setattr(interface.App, "_demander_trajet", lambda self, d: None)
    monkeypatch.setattr(interface.App, "_aide_adzuna", lambda self, bienvenue=False: None)
    Stockage().enregistrer([Offre("Manuel", str(i), f"Poste {i}", score=s) for i, s in enumerate((90, 80, 70, 10))])
    a = interface.App()
    a.update()
    yield a
    a.destroy()


def test_masquer_annuler_et_favoris(app):
    ordre = lambda: list(app.arbre.get_children())
    assert ordre() == ["Manuel:0", "Manuel:1", "Manuel:2"]  # la 3 est sous le seuil
    app.arbre.selection_set("Manuel:0")
    app.masquer()
    assert ordre()[-1] == "Manuel:0" and app.arbre.selection() == ("Manuel:1",)  # on passe à la suivante
    app.annuler_masquage()
    assert ordre()[0] == "Manuel:0" and app.arbre.selection() == ("Manuel:0",)
    app.annuler_masquage()  # plus rien à annuler : sans erreur
    app.favori()
    app.base.maj("Manuel:3", favori=1)  # un favori reste visible, même sous le seuil
    app.rafraichir()
    assert "Manuel:3" in ordre() and app.arbre.item("Manuel:0", "values")[0].startswith("★")
    app.v_favoris.set(True)
    app.rafraichir()
    assert ordre() == ["Manuel:0", "Manuel:3"]


def test_mode_sombre_colonnes_et_criteres_gardes(app, monkeypatch):
    from tkinter import ttk
    fond = lambda: ttk.Style(app).lookup("TFrame", "background")
    clair = fond()
    app.bt_mode.invoke()
    assert fond() != clair and config.load()["mode_sombre"] is True
    app.bt_mode.invoke()
    assert fond() == clair and config.load()["mode_sombre"] is False
    app.v_colonnes["source"].set(False)
    app._choisir_colonnes()
    assert config.load()["colonnes_cachees"] == ["source"] and "source" not in app.arbre["displaycolumns"]
    app._deplier(True, enregistrer=True)
    assert config.load()["criteres_deplies"] is True and app.cadre_plus.winfo_manager() == "grid"


def test_parametres_enregistres_depuis_toutes_les_pages(app, monkeypatch):
    from rechercheemploi import interface
    monkeypatch.setattr(interface.messagebox, "showinfo", lambda *a, **k: None)
    for cle, v in {"nom": "Test", "smtp_port": "465", "ia_appels_max": "3", "anthropic_api_key": "k"}.items():
        app.v_p[cle].set(v)
    app.v_ft_site.set(True)
    app.v_entreprises["Lidl"].set(False)
    app._sauver()
    r = config.load()
    assert r["entreprises"] == ["Monoprix", "Veolia"]
    assert (r["nom"], r["smtp_port"], r["ia_appels_max"], r["anthropic_api_key"], r["ft_site"]) == ("Test", 465, 3, "k", True)
