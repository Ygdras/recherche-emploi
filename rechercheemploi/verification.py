"""Vérifie si les offres sont toujours en ligne, à un rythme raisonnable (une requête toutes les 2 à 3 s)."""
import random
import time

import requests

from .sources import francetravail_site

NAVIGATEUR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RechercheEmploi/1.0",
              "Accept-Language": "fr-FR,fr;q=0.9"}
_FERMEE = ["n'accepte plus de candidatures", "no longer accepting applications", "offre n'est plus disponible",
           "offre a expiré", "offre expirée", "cette offre n'existe plus", "job is no longer available",
           "cette annonce n'est plus en ligne", "poste a été pourvu"]


def page_existe(url: str) -> bool | None:
    try:
        r = requests.get(url, headers=NAVIGATEUR, timeout=20, allow_redirects=True)
    except requests.RequestException:
        return None
    if r.status_code in (404, 410):
        return False
    if r.status_code != 200:
        return None  # bloqué ou erreur : on ne conclut pas
    bas = r.text.lower()
    if any(m in bas for m in _FERMEE):
        return False
    return True


def verifier(lignes: list[dict], ft_client=None, progression=None, stop=lambda: False) -> dict[str, bool | None]:
    resultats = {}
    ft_site = francetravail_site.Site(stop)  # robots.txt et pauses gérés par la source
    for i, d in enumerate(lignes):
        if stop():
            break
        o = d["offre"]
        etat = None
        if o.source == "France Travail" and ft_client is not None:
            try:
                etat = ft_client.existe(o.source_id)
            except Exception:
                etat = None
            time.sleep(0.3)
        elif o.source == francetravail_site.SOURCE:
            if ft_site is not None:
                try:
                    etat = ft_site.existe(o.url)
                except francetravail_site.SiteArrete:
                    ft_site = None  # refus du site : on n'insiste pas pour les autres offres
        elif o.url:
            etat = page_existe(o.url)
            time.sleep(random.uniform(2, 3))
        resultats[d["cle"]] = etat
        if progression:
            progression(i + 1, len(lignes))
    return resultats
