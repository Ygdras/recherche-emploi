"""API officielle « Offres d'emploi v2 » de France Travail (gratuite, clé sur francetravail.io)."""
import time
import requests

from ..models import Offre
from .. import salaire

TOKEN_URL = "https://entreprise.francetravail.fr/connexion/oauth2/access_token?realm=%2Fpartenaire"
API = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres"

_CONTRATS = {"CDI": "CDI", "CDD": "CDD", "MIS": "Intérim", "LIB": "Freelance", "FRA": "Freelance"}


class FranceTravail:
    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self._token = None
        self._expire = 0.0

    def _jeton(self) -> str:
        if self._token and time.time() < self._expire - 30:
            return self._token
        derniere = None
        for scope in ("api_offresdemploiv2 o2dsoffre", "api_offresdemploiv2"):
            r = requests.post(TOKEN_URL, data={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "scope": scope,
            }, timeout=20)
            if r.ok:
                d = r.json()
                self._token = d["access_token"]
                self._expire = time.time() + int(d.get("expires_in", 1400))
                return self._token
            derniere = r
        raise RuntimeError(f"France Travail : identifiants refusés ({derniere.status_code}). "
                           "Vérifiez l'identifiant et la clé secrète dans Paramètres.")

    def _get(self, url, params=None):
        for essai in range(3):
            r = requests.get(url, params=params, timeout=30,
                             headers={"Authorization": f"Bearer {self._jeton()}", "Accept": "application/json"})
            if r.status_code == 429:  # trop de requêtes : on patiente poliment
                time.sleep(2 + essai * 2)
                continue
            return r
        return r

    def rechercher(self, mots_cles: str, code_insee: str = "", rayon_km: int = 30, max_offres: int = 300) -> list[Offre]:
        offres: list[Offre] = []
        debut = 0
        while debut < max_offres:
            fin = min(debut + 149, max_offres - 1)
            params = {"motsCles": mots_cles, "range": f"{debut}-{fin}", "sort": 1}
            if code_insee:
                params["commune"] = code_insee
                params["distance"] = int(rayon_km)
            r = self._get(API + "/search", params)
            if r.status_code == 204:
                break
            if r.status_code not in (200, 206):
                raise RuntimeError(f"France Travail : erreur {r.status_code} - {r.text[:200]}")
            res = r.json().get("resultats", [])
            offres += [self._convertir(o) for o in res]
            if r.status_code == 200 or len(res) < (fin - debut + 1):
                break
            debut = fin + 1
            time.sleep(0.3)
        return offres

    def existe(self, offre_id: str) -> bool | None:
        r = self._get(f"{API}/{offre_id}")
        if r.status_code == 200:
            return True
        if r.status_code in (204, 404, 410):
            return False
        return None

    @staticmethod
    def _convertir(o: dict) -> Offre:
        lieu = o.get("lieuTravail") or {}
        sal = (o.get("salaire") or {}).get("libelle", "") or ""
        smin, smax = salaire.annuel(sal)
        nature = (o.get("natureContrat") or "").lower()
        contrat = "Alternance" if ("apprentissage" in nature or "professionnalisation" in nature or o.get("alternance")) \
            else _CONTRATS.get(o.get("typeContrat", ""), "Autre")
        contact = o.get("contact") or {}
        url = (o.get("origineOffre") or {}).get("urlOrigine") or \
            f"https://candidat.francetravail.fr/offres/recherche/detail/{o.get('id')}"
        return Offre(
            source="France Travail", source_id=str(o.get("id")),
            titre=o.get("intitule", ""), entreprise=(o.get("entreprise") or {}).get("nom", "") or "",
            lieu=lieu.get("libelle", ""), lat=lieu.get("latitude"), lon=lieu.get("longitude"),
            contrat=contrat, contrat_detail=" ".join(filter(None, [o.get("typeContratLibelle"), o.get("dureeTravailLibelle")])),
            salaire_texte=sal, salaire_min=smin, salaire_max=smax,
            description=o.get("description", ""), url=url,
            email_contact=contact.get("courriel", "") if "@" in (contact.get("courriel") or "") else "",
            date_publication=(o.get("dateCreation") or "")[:10],
        )
