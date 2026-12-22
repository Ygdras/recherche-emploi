"""Itinéraire détaillé du domicile à une offre : durée, lignes de bus, métro, RER, tram, et tracé pour la carte.

- Transports en commun : Transitous (https://transitous.org/api/), service libre tenu par des bénévoles, sans clé.
  Leurs règles : code libre, usage non commercial, peu d'appels (720 par jour au plus), User-Agent avec un contact.
  On n'appelle donc que pour l'offre affichée, jamais pour toute la liste, avec un cache et APPELS_JOUR.
- Voiture, vélo, à pied : serveurs OSRM d'OpenStreetMap, comme dans geo.py.
"""
import time
from datetime import datetime, timedelta, timezone

import requests

from . import __version__, cache, geo

DEPOT = "https://github.com/Ygdras/recherche-emploi"
USER_AGENT = f"RechercheEmploi/{__version__} (+{DEPOT})"
URL_TRANSITOUS = "https://api.transitous.org/api/v1/plan"
APPELS_JOUR = 300
CACHE_S = 30 * 86400
_RAILS = ("REGIONAL_RAIL", "SUBURBAN", "RAIL", "REGIONAL_FAST_RAIL", "LONG_DISTANCE", "HIGHSPEED_RAIL", "NIGHT_RAIL")
_NOMS = {"BUS": "Bus", "COACH": "Car", "TRAM": "Tram", "SUBWAY": "Métro", "FERRY": "Bateau", "FUNICULAR": "Funiculaire",
         "WALK": "À pied"}
_COULEUR_SEULE = {"Voiture": "#1a73e8", "Vélo": "#188038", "À pied": "#5f6368"}


class ErreurItineraire(Exception):
    """Message affichable tel quel."""


def decoder(points: str, precision: int = 5) -> list[list[float]]:
    """Tracé compressé (« encoded polyline ») -> [[lat, lon], …]."""
    res, i, lat, lon = [], 0, 0, 0
    while i < len(points):
        valeurs = []
        for _ in range(2):
            n = decalage = 0
            while True:
                b = ord(points[i]) - 63
                i += 1
                n |= (b & 31) << decalage
                decalage += 5
                if b < 32:
                    break
            valeurs.append(~(n >> 1) if n & 1 else n >> 1)
        lat, lon = lat + valeurs[0], lon + valeurs[1]
        res.append([lat / 10 ** precision, lon / 10 ** precision])
    return res


def prochain_jour_8h(maintenant: datetime | None = None) -> str:
    """Prochain jour de semaine à 8 h (heure du PC), en temps universel."""
    j = (maintenant or datetime.now()) + timedelta(days=1)
    while j.weekday() >= 5:
        j += timedelta(days=1)
    return j.replace(hour=8, minute=0, second=0, microsecond=0).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _nom_ligne(mode: str, ligne: str) -> str:
    if mode in _RAILS:
        return f"RER {ligne}" if ligne in ("A", "B", "C", "D", "E") else f"Train {ligne}".strip()
    return f"{_NOMS.get(mode, 'Ligne')} {ligne}".strip()


def _couleur(x) -> str:
    x = str(x or "").lstrip("#")
    try:
        int(x, 16)
        return f"#{x}" if len(x) == 6 else "#444444"
    except ValueError:
        return "#444444"


def lire_transitous(donnees: dict) -> dict:
    """Réponse de Transitous -> {minutes, correspondances, etapes}. Le trajet le plus court, à correspondances égales."""
    choix = list(donnees.get("itineraries") or []) + list(donnees.get("direct") or [])
    if not choix:
        raise ErreurItineraire("Aucun trajet en transports en commun trouvé pour cette offre.")
    it = min(choix, key=lambda x: x["duration"] + 180 * x.get("transfers", 0))
    etapes = []
    for leg in it["legs"]:
        a_pied = leg["mode"] == "WALK"
        minutes = max(1, round(leg["duration"] / 60))
        if a_pied and leg["duration"] < 60:
            continue
        geometrie = leg.get("legGeometry") or {}
        etapes.append({
            "mode": leg["mode"], "minutes": minutes,
            "nom": f"À pied {minutes} min" if a_pied else
            _nom_ligne(leg["mode"], str(leg.get("displayName") or leg.get("routeShortName") or "")),
            "couleur": "#5f6368" if a_pied else _couleur(leg.get("routeColor")),
            "direction": leg.get("headsign") or "",
            "de": _lieu(leg["from"]), "a": _lieu(leg["to"]),
            "arrets": 0 if a_pied else len(leg.get("intermediateStops") or []) + 1,
            "trace": decoder(geometrie.get("points", ""), geometrie.get("precision", 7)),
        })
    return {"minutes": max(1, round(it["duration"] / 60)), "correspondances": it.get("transfers", 0), "etapes": etapes}


def _lieu(p: dict) -> str:
    return {"START": "domicile", "END": "lieu de l'offre"}.get(p.get("name"), p.get("name") or "")


def _cle(transport, a_lat, a_lon, b_lat, b_lon) -> str:
    return f"trajet|{transport}|{a_lat:.4f},{a_lon:.4f}|{b_lat:.4f},{b_lon:.4f}"


def en_cache(transport: str, a_lat, a_lon, b_lat, b_lon) -> dict | None:
    return cache.lire(_cle(transport, a_lat, a_lon, b_lat, b_lon), CACHE_S)


def calculer(transport: str, a_lat, a_lon, b_lat, b_lon) -> dict:
    """{transport, minutes, correspondances, etapes}. ErreurItineraire si le trajet n'est pas disponible."""
    deja = en_cache(transport, a_lat, a_lon, b_lat, b_lon)
    if deja:
        return deja
    try:
        if transport == "Transports en commun":
            if not cache.compter("transitous", APPELS_JOUR):
                raise ErreurItineraire("Nombre maximum d'itinéraires atteint pour aujourd'hui (service gratuit).")
            r = requests.get(URL_TRANSITOUS, timeout=30, headers={"User-Agent": USER_AGENT}, params={
                "fromPlace": f"{a_lat:.5f},{a_lon:.5f}", "toPlace": f"{b_lat:.5f},{b_lon:.5f}",
                "time": prochain_jour_8h(), "numItineraries": 3})
            if r.status_code != 200:
                raise ErreurItineraire(f"Le service d'itinéraires ne répond pas (erreur {r.status_code}).")
            res = lire_transitous(r.json())
        else:
            r = requests.get(f"https://routing.openstreetmap.de/{geo._OSRM[transport]}/route/v1/driving/"
                             f"{a_lon},{a_lat};{b_lon},{b_lat}", timeout=20,
                             params={"overview": "full", "geometries": "polyline"}, headers={"User-Agent": geo.USER_AGENT})
            time.sleep(1.0)  # serveur public : 1 requête par seconde maximum
            routes = r.json().get("routes") if r.status_code == 200 else None
            if not routes:
                raise ErreurItineraire("Aucun itinéraire trouvé pour cette offre.")
            minutes = max(1, round(routes[0]["duration"] / 60))
            res = {"minutes": minutes, "correspondances": 0, "etapes": [{
                "mode": transport, "minutes": minutes, "couleur": _COULEUR_SEULE[transport], "direction": "",
                "nom": f"{transport} {minutes} min · {routes[0]['distance'] / 1000:.1f} km".replace(".", ","),
                "de": "domicile", "a": "lieu de l'offre", "arrets": 0, "trace": decoder(routes[0]["geometry"], 5)}]}
    except requests.RequestException as e:
        raise ErreurItineraire("Itinéraire indisponible : vérifiez votre connexion Internet.") from e
    except (ValueError, KeyError, TypeError, IndexError) as e:
        raise ErreurItineraire("Réponse du service d'itinéraires illisible.") from e
    res["transport"] = transport
    cache.ecrire(_cle(transport, a_lat, a_lon, b_lat, b_lon), res)
    return res


def texte_etape(e: dict) -> str:
    """Une ligne lisible : « Métro 5 : Stalingrad → Bobigny (direction …), 9 arrêts, 14 min »."""
    if e["mode"] == "WALK":
        return f"{e['nom']} jusqu'à : {e['a']}"
    if not e["arrets"]:
        return e["nom"]
    return (f"{e['nom']} : {e['de']} → {e['a']}" + (f" (direction {e['direction']})" if e["direction"] else "")
            + f", {e['arrets']} arrêt{'s' if e['arrets'] > 1 else ''}, {e['minutes']} min")
