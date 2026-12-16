"""Géolocalisation (Base Adresse Nationale) et temps de trajet.

- Voiture / vélo / à pied : serveurs OSRM publics d'OpenStreetMap (gratuits, sans clé).
- Transports en commun : API Navitia (clé gratuite sur navitia.io) ; sinon estimation.
"""
import math
import time
from datetime import datetime, timedelta

import requests

_cache: dict = {}
_OSRM = {"Voiture": "routed-car", "Vélo": "routed-bike", "À pied": "routed-foot"}
_VITESSE = {"Voiture": 45, "Vélo": 15, "À pied": 4.5, "Transports en commun": 18}  # km/h moyens pour l'estimation


def geocoder(adresse: str) -> dict | None:
    """Renvoie {lat, lon, insee, ville} ou None."""
    if not adresse.strip():
        return None
    if ("geo", adresse) in _cache:
        return _cache[("geo", adresse)]
    r = requests.get("https://api-adresse.data.gouv.fr/search/", params={"q": adresse, "limit": 1}, timeout=15)
    res = None
    if r.ok and r.json().get("features"):
        f = r.json()["features"][0]
        lon, lat = f["geometry"]["coordinates"]
        p = f["properties"]
        res = {"lat": lat, "lon": lon, "insee": p.get("citycode", ""), "ville": p.get("city", "")}
    _cache[("geo", adresse)] = res
    return res


def distance_km(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def estimation(transport: str, a_lat, a_lon, b_lat, b_lon) -> float:
    d = distance_km(a_lat, a_lon, b_lat, b_lon) * 1.3  # les routes ne sont pas droites
    attente = 10 if transport == "Transports en commun" else 0
    return round(d / _VITESSE.get(transport, 40) * 60 + attente)


def _prochain_lundi_8h() -> str:
    j = datetime.now() + timedelta(days=1)
    while j.weekday() != 0:
        j += timedelta(days=1)
    return j.strftime("%Y%m%dT080000")


def trajet_minutes(transport: str, a_lat, a_lon, b_lat, b_lon, navitia_key: str = "") -> tuple[float | None, bool]:
    """Renvoie (minutes, estimé?)."""
    if None in (a_lat, a_lon, b_lat, b_lon):
        return None, False
    cle = (transport, round(a_lat, 4), round(a_lon, 4), round(b_lat, 4), round(b_lon, 4))
    if cle in _cache:
        return _cache[cle]
    res = None
    try:
        if transport in _OSRM:
            url = (f"https://routing.openstreetmap.de/{_OSRM[transport]}/route/v1/driving/"
                   f"{a_lon},{a_lat};{b_lon},{b_lat}?overview=false")
            r = requests.get(url, timeout=15, headers={"User-Agent": "RechercheEmploi/1.0 (usage personnel)"})
            if r.ok and r.json().get("routes"):
                res = (round(r.json()["routes"][0]["duration"] / 60), False)
            time.sleep(1.0)  # serveur public : 1 requête par seconde maximum
        elif transport == "Transports en commun" and navitia_key:
            r = requests.get(f"https://api.navitia.io/v1/coverage/{a_lon};{a_lat}/journeys",
                             params={"from": f"{a_lon};{a_lat}", "to": f"{b_lon};{b_lat}",
                                     "datetime": _prochain_lundi_8h(), "count": 1},
                             headers={"Authorization": navitia_key}, timeout=20)
            if r.ok and r.json().get("journeys"):
                res = (round(min(j["duration"] for j in r.json()["journeys"]) / 60), False)
    except (requests.RequestException, ValueError, KeyError):
        res = None
    if res is None:
        res = (estimation(transport, a_lat, a_lon, b_lat, b_lon), True)
    _cache[cle] = res
    return res
