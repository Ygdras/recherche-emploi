"""API officielle Adzuna (agrégateur : sites d'emploi, sites d'entreprises...). Clé gratuite sur developer.adzuna.com.

Chaque utilisateur a sa propre clé, avec son propre quota : le programme compte les appels (classe Quota)
et ne le dépasse jamais.
"""
import json
import time
from datetime import datetime, timedelta

import requests

from .. import config
from ..models import Offre

API = "https://api.adzuna.com/v1/api/jobs/fr/search/{page}"
_CONTRATS = {"permanent": "CDI", "contract": "CDD"}
LIMITES = {"minute": 25, "jour": 250, "semaine": 1000, "mois": 2500}  # quota gratuit habituel (voir son compte Adzuna)
PAGES_MAX = 2          # 2 x 50 offres par mot-clé
PAUSE_S = 3.0          # 20 appels par minute au plus


class QuotaAtteint(Exception):
    pass


class Quota:
    """Appels Adzuna des 31 derniers jours, enregistrés dans Documents/RechercheEmploi/adzuna_quota.json."""

    def __init__(self, reglages: dict | None = None, maintenant=datetime.now):
        r = reglages or {}
        self.limites = dict(LIMITES)
        if r.get("adzuna_limite_jour"):
            self.limites["jour"] = int(r["adzuna_limite_jour"])
        if r.get("adzuna_limite_mois"):
            self.limites["mois"] = int(r["adzuna_limite_mois"])
        self.maintenant = maintenant

    @staticmethod
    def fichier():
        return config.DATA_DIR / "adzuna_quota.json"

    def _appels(self) -> list[datetime]:
        try:
            return [datetime.fromisoformat(t) for t in json.loads(self.fichier().read_text(encoding="utf-8"))]
        except (OSError, ValueError):
            return []

    def utilises(self) -> dict[str, int]:
        n = self.maintenant()
        debuts = {"minute": n - timedelta(minutes=1),
                  "jour": n.replace(hour=0, minute=0, second=0, microsecond=0),
                  "semaine": n - timedelta(days=7),
                  "mois": n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)}
        appels = self._appels()
        return {k: sum(1 for t in appels if t >= d) for k, d in debuts.items()}

    def restants(self) -> dict[str, int]:
        u = self.utilises()
        return {k: max(0, self.limites[k] - u[k]) for k in self.limites}

    def restant(self) -> int:
        return min(self.restants().values())

    def noter(self) -> None:
        n = self.maintenant()
        garder = [t for t in self._appels() if t >= n - timedelta(days=31)] + [n]
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.fichier().write_text(json.dumps([t.isoformat(timespec="seconds") for t in garder]), encoding="utf-8")

    def texte(self) -> str:
        u = self.utilises()
        return (f"Appels Adzuna utilisés : aujourd'hui {u['jour']} / {self.limites['jour']}, "
                f"ce mois-ci {u['mois']} / {self.limites['mois']}")


_dernier_appel = 0.0


def _appel(quota: Quota, page: int, params: dict, pause: float = PAUSE_S) -> requests.Response:
    """Un appel compté et espacé. Si Adzuna refuse les paramètres d'économie (erreur 400), on réessaie sans eux."""
    global _dernier_appel
    if quota.restant() <= 0:
        raise QuotaAtteint()
    attente = pause - (time.monotonic() - _dernier_appel)
    if attente > 0:
        time.sleep(attente)
    _dernier_appel = time.monotonic()
    quota.noter()
    r = requests.get(API.format(page=page), params=params, timeout=30)
    if r.status_code == 400 and ("max_days_old" in params or "sort_by" in params):
        params.pop("max_days_old", None)
        params.pop("sort_by", None)
        return _appel(quota, page, params, pause)
    return r


def _verifier(r: requests.Response) -> None:
    if r.status_code in (401, 403):
        raise RuntimeError("Adzuna : clé refusée. Vérifiez l'App ID et l'App Key dans Paramètres.")
    if r.status_code == 429:
        raise QuotaAtteint()
    if not r.ok:
        raise RuntimeError(f"Adzuna : erreur {r.status_code}. Réessayez plus tard.")


def rechercher(app_id: str, app_key: str, mots_cles: str, ville: str = "", rayon_km: int = 30,
               jours_max: int = 30, quota: Quota | None = None, journal=print, pause=PAUSE_S) -> list[Offre]:
    quota = quota or Quota()
    offres: list[Offre] = []
    for page in range(1, PAGES_MAX + 1):
        params = {"app_id": app_id, "app_key": app_key, "what": mots_cles, "results_per_page": 50,
                  "max_days_old": int(jours_max), "sort_by": "date", "content-type": "application/json"}
        if ville:
            params["where"] = ville
            params["distance"] = int(rayon_km)
        try:
            r = _appel(quota, page, params, pause)
            _verifier(r)
        except QuotaAtteint:
            journal(f"  ⚠ Quota Adzuna atteint : {len(offres)} offres récupérées, la suite au prochain créneau "
                    "(demain ou dans une minute).")
            break
        res = r.json().get("results", [])
        offres += [_convertir(o) for o in res]
        if len(res) < 50:
            break
    return offres


def tester(app_id: str, app_key: str, quota: Quota | None = None) -> str:
    """Un seul appel pour vérifier la clé."""
    quota = quota or Quota()
    try:
        r = _appel(quota, 1, {"app_id": app_id, "app_key": app_key, "results_per_page": 1,
                              "content-type": "application/json"})
        _verifier(r)
    except QuotaAtteint:
        return "Quota Adzuna atteint pour aujourd'hui : réessayez demain."
    total = r.json().get("count", 0)
    return f"Clé valide ✔  ({total:,} offres disponibles en France).".replace(",", " ")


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
