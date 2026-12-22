"""Tests de la carte, des itinéraires, des couleurs et du tri (sans Internet ni fenêtre)."""
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("RECHERCHE_EMPLOI_DIR", tempfile.mkdtemp())

import pytest

from rechercheemploi import cache, carte, config, couleurs, geo, itineraire, liens
from rechercheemploi.widgets import ordonner

REPONSE = json.loads((Path(__file__).parent / "fixtures" / "transitous_nation_bobigny.json").read_text(encoding="utf-8"))
NATION, BOBIGNY = (48.8484, 2.3959), (48.9067, 2.4497)


def test_decoder_un_trace():
    # exemple de la documentation du format
    assert itineraire.decoder("_p~iF~ps|U_ulLnnqC_mqNvxq`@") == [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]]
    assert itineraire.decoder("") == []


def test_lecture_transitous():
    r = itineraire.lire_transitous(REPONSE)
    assert r["minutes"] == 32 and r["correspondances"] == 1  # le plus court des deux
    lignes = [e for e in r["etapes"] if e["arrets"]]
    assert [e["nom"] for e in lignes] == ["Métro 2", "Métro 5"] and lignes[0]["couleur"] == "#0055c8"
    assert lignes[1]["a"] == "Bobigny - Pablo Picasso" and r["etapes"][-1]["a"] == "lieu de l'offre"
    lat, lon = lignes[0]["trace"][0]
    assert abs(lat - NATION[0]) < 0.01 and abs(lon - NATION[1]) < 0.01
    texte = itineraire.texte_etape(lignes[0])
    assert texte.startswith("Métro 2 : Nation → ") and "arrêts" in texte and "direction Porte Dauphine" in texte
    with pytest.raises(itineraire.ErreurItineraire, match="Aucun trajet"):
        itineraire.lire_transitous({"itineraries": []})


@pytest.mark.parametrize("mode, ligne, nom", [("REGIONAL_RAIL", "B", "RER B"), ("SUBURBAN", "H", "Train H"),
                                               ("BUS", "615", "Bus 615"), ("TRAM", "T1", "Tram T1"), ("X", "", "Ligne")])
def test_nom_des_lignes(mode, ligne, nom):
    assert itineraire._nom_ligne(mode, ligne) == nom


def test_un_seul_appel_puis_cache_et_plafond(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    appels = []

    def get(url, **k):
        appels.append((url, k))
        return SimpleNamespace(status_code=200, json=lambda: REPONSE)
    monkeypatch.setattr(itineraire.requests, "get", get)
    a = itineraire.calculer("Transports en commun", *NATION, *BOBIGNY)
    assert itineraire.calculer("Transports en commun", *NATION, *BOBIGNY) == a and len(appels) == 1
    assert "github.com" in appels[0][1]["headers"]["User-Agent"]  # contact exigé par Transitous
    # la recherche réutilise ce trajet au lieu d'une estimation
    geo._cache.clear()
    assert geo.trajet_minutes("Transports en commun", *NATION, *BOBIGNY) == (32, False)
    monkeypatch.setattr(itineraire, "APPELS_JOUR", 1)
    with pytest.raises(itineraire.ErreurItineraire, match="maximum"):
        itineraire.calculer("Transports en commun", 48.0, 2.0, *BOBIGNY)
    assert len(appels) == 1


def test_erreurs_affichables(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)

    def coupe(*a, **k):
        raise itineraire.requests.ConnectionError("x")
    monkeypatch.setattr(itineraire.requests, "get", coupe)
    with pytest.raises(itineraire.ErreurItineraire, match="connexion Internet"):
        itineraire.calculer("Transports en commun", *NATION, *BOBIGNY)
    monkeypatch.setattr(itineraire.requests, "get", lambda *a, **k: SimpleNamespace(status_code=503))
    with pytest.raises(itineraire.ErreurItineraire, match="503"):
        itineraire.calculer("Transports en commun", *NATION, *BOBIGNY)


def test_compteur_par_jour(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    assert [cache.compter("x", 2) for _ in range(3)] == [True, True, False]
    cache.ecrire("a", {"é": 1})
    assert cache.lire("a", 60) == {"é": 1} and cache.lire("a", -1) is None and cache.lire("b", 60) is None


def test_depart_un_jour_de_semaine():
    for jour in (18, 19, 20):  # vendredi, samedi, dimanche -> lundi 21/12/2026
        assert itineraire.prochain_jour_8h(datetime(2026, 12, jour, 15)).startswith("2026-12-21T")


def test_projection_et_cadrage():
    assert carte.projeter(0, 0, 0) == (128, 128)
    x, y = carte.projeter(48.8584, 2.2945, 15)  # tour Eiffel
    assert (int(x // 256), int(y // 256)) == (16592, 11272)
    z, cx, cy = carte.cadrer([NATION, BOBIGNY], 340, 230)
    for p in (NATION, BOBIGNY):
        px, py = carte.projeter(*p, z)
        assert abs(px - cx) <= 170 and abs(py - cy) <= 115


def test_tuiles_en_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    appels = []
    monkeypatch.setattr(carte.requests, "get", lambda url, **k: appels.append(url) or
                        SimpleNamespace(status_code=200, content=b"png"))
    assert carte._charger(3, 4, 2) == carte._charger(3, 4, 2) == b"png" and len(appels) == 1


def test_degrade_du_score():
    r0, v0, _ = couleurs.rvb(0)
    r1, v1, _ = couleurs.rvb(100)
    assert r0 > 150 and v0 == 0 and v1 > r1 and v1 < 120          # rouge vif ; vert foncé
    r, v, b = couleurs.rvb(50)
    assert r > 200 and v > 180 and b < 100                         # jaune au milieu
    assert couleurs.couleur(-5) == couleurs.couleur(0) and couleurs.couleur(150) == couleurs.couleur(100)
    assert couleurs.texte_sur(couleurs.couleur(100)) == "#ffffff" and couleurs.texte_sur("#facd28") == "#000000"
    assert couleurs.pastille(72).size == (40, 18)


def test_tri_vides_a_la_fin_et_masquees_en_bas():
    v = {"a": 30, "b": None, "c": 100, "d": 9, "m": 99, "n": None}
    assert ordonner(list("abcdmn"), v, True, {"m", "n"}) == ["c", "a", "d", "b", "m", "n"]
    assert ordonner(list("abcdmn"), v, False, {"m", "n"}) == ["d", "a", "c", "b", "m", "n"]


def test_lien_google_maps():
    u = liens.itineraire_google("Place de la Nation, Paris", "48.9,2.4", "Transports en commun")
    assert u.startswith("https://www.google.com/maps/dir/?api=1") and "travelmode=transit" in u and "48.9%2C2.4" in u
