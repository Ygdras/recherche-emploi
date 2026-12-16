"""API officielle Adzuna (agrégateur : Indeed, HelloWork, sites d'entreprises...). Clé gratuite sur developer.adzuna.com."""
import time
import requests

from ..models import Offre

API = "https://api.adzuna.com/v1/api/jobs/fr/search/{page}"
_CONTRATS = {"permanent": "CDI", "contract": "CDD"}


def rechercher(app_id: str, app_key: str, mots_cles: str, ville: str = "", rayon_km: int = 30,
               max_offres: int = 200) -> list[Offre]:
    offres: list[Offre] = []
    page = 1
    while len(offres) < max_offres and page <= 10:
        params = {"app_id": app_id, "app_key": app_key, "what": mots_cles, "results_per_page": 50,
                  "content-type": "application/json"}
        if ville:
            params["where"] = ville
            params["distance"] = int(rayon_km)
        r = requests.get(API.format(page=page), params=params, timeout=30)
        if r.status_code in (401, 403):
            raise RuntimeError("Adzuna : clé refusée. Vérifiez l'App ID et l'App Key dans Paramètres.")
        if not r.ok:
            raise RuntimeError(f"Adzuna : erreur {r.status_code} - {r.text[:200]}")
        res = r.json().get("results", [])
        if not res:
            break
        offres += [_convertir(o) for o in res]
        page += 1
        time.sleep(0.5)
    return offres[:max_offres]


def _convertir(o: dict) -> Offre:
    titre = (o.get("title") or "").replace("<strong>", "").replace("</strong>", "")
    smin, smax = o.get("salary_min"), o.get("salary_max")
    predit = o.get("salary_is_predicted") in (1, "1", True)
    if smin and predit:
        texte = f"≈ {round(smin):,} – {round(smax or smin):,} € / an (estimation Adzuna)".replace(",", " ")
        smin = smax = None  # une estimation ne sert pas au filtre
    elif smin:
        texte = f"{round(smin):,} – {round(smax or smin):,} € / an".replace(",", " ")
    else:
        texte = ""
    contrat = _CONTRATS.get(o.get("contract_type") or "", "Autre")
    t = titre.lower()
    if "altern" in t or "apprenti" in t:
        contrat = "Alternance"
    elif "intérim" in t or "interim" in t:
        contrat = "Intérim"
    return Offre(
        source="Adzuna", source_id=str(o.get("id")), titre=titre,
        entreprise=(o.get("company") or {}).get("display_name", ""),
        lieu=(o.get("location") or {}).get("display_name", ""),
        lat=o.get("latitude"), lon=o.get("longitude"),
        contrat=contrat, contrat_detail=" ".join(filter(None, [o.get("contract_type"), o.get("contract_time")])),
        salaire_texte=texte, salaire_min=smin, salaire_max=smax,
        description=o.get("description", ""), url=o.get("redirect_url", ""),
        date_publication=(o.get("created") or "")[:10],
    )
