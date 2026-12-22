"""Recherches toutes prêtes à ouvrir dans le navigateur, sans compte ni clé.

Le programme ne lit pas ces pages : il ouvre seulement le navigateur sur la recherche (pas de scraping).
"""
from urllib.parse import urlencode, quote, quote_plus

SITES = ["France Travail", "Indeed", "HelloWork", "LinkedIn", "Welcome to the Jungle"]


def liens_recherche(mots: str, ville: str = "", rayon_km: int = 0, insee: str = "") -> dict[str, str]:
    mots, ville = mots.strip(), ville.strip()
    rayon = int(rayon_km or 0)

    def u(base, params, via=quote_plus):
        return base + "?" + urlencode({k: v for k, v in params.items() if v not in ("", None, 0)}, quote_via=via)

    return {
        "France Travail": u("https://candidat.francetravail.fr/offres/recherche",
                            {"motsCles": mots, "lieux": insee, "rayon": rayon if insee else 0, "offresPartenaires": "true"}),
        "Indeed": u("https://fr.indeed.com/jobs", {"q": mots, "l": ville, "radius": rayon if ville else 0}),
        "HelloWork": u("https://www.hellowork.com/fr-fr/emploi/recherche.html", {"k": mots, "l": ville}),
        "LinkedIn": u("https://www.linkedin.com/jobs/search/",
                      {"keywords": mots, "location": ville, "distance": rayon if ville else 0}, via=quote),
        "Welcome to the Jungle": u("https://www.welcometothejungle.com/fr/jobs",
                                   {"query": mots, "aroundQuery": ville}, via=quote),
    }


_GOOGLE = {"Voiture": "driving", "Transports en commun": "transit", "Vélo": "bicycling", "À pied": "walking"}


def itineraire_google(depart: str, arrivee: str, transport: str) -> str:
    """Itinéraire à ouvrir dans Google Maps (adresse publique, sans clé)."""
    return "https://www.google.com/maps/dir/?" + urlencode(
        {"api": 1, "origin": depart, "destination": arrivee, "travelmode": _GOOGLE.get(transport, "transit")})
