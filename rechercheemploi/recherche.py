"""Enchaîne : recherche sur les sources, trajets, score, filtres."""
from . import geo, cv, config
from .models import Offre
from .sources import francetravail, adzuna


def lancer(reglages: dict, journal=print, stop=lambda: False, jours_max: int = 30) -> list[Offre]:
    mots_cles = reglages["mots_cles"].strip()
    if not mots_cles:
        raise ValueError("Indiquez au moins un métier ou un mot-clé dans Paramètres.")
    depart = geo.geocoder(reglages["adresse"]) if reglages["adresse"] else None
    if reglages["adresse"] and not depart:
        journal("⚠ Adresse de départ introuvable : pas de calcul de trajet.")
    offres: list[Offre] = []
    quota = adzuna.Quota(reglages)
    avant = quota.utilises()["jour"]
    for terme in [t.strip() for t in mots_cles.split(";") if t.strip()]:
        if reglages["ft_client_id"] and reglages["ft_client_secret"]:
            journal(f"France Travail : « {terme} »…")
            try:
                ft = francetravail.FranceTravail(reglages["ft_client_id"], reglages["ft_client_secret"])
                r = ft.rechercher(terme, depart["insee"] if depart else "", reglages["rayon_km"])
                journal(f"  {len(r)} offres")
                offres += r
            except Exception as e:
                journal(f"  ✖ {e}")
        if reglages["adzuna_app_id"] and reglages["adzuna_app_key"]:
            journal(f"Adzuna : « {terme} »…")
            try:
                r = adzuna.rechercher(reglages["adzuna_app_id"], reglages["adzuna_app_key"], terme,
                                      depart["ville"] if depart else "", reglages["rayon_km"],
                                      jours_max=jours_max, quota=quota, journal=journal)
                journal(f"  {len(r)} offres")
                offres += r
            except Exception as e:
                journal(f"  ✖ {e}")
        if stop():
            break
    if reglages["adzuna_app_id"] and reglages["adzuna_app_key"]:
        utilises = quota.utilises()["jour"] - avant
        r = quota.restants()
        journal(f"Adzuna : {utilises} appel(s) utilisé(s), il en reste {r['jour']} aujourd'hui "
                f"et {r['mois']} ce mois-ci.")
    if not (reglages["ft_client_id"] or reglages["adzuna_app_id"]):
        raise ValueError("Aucune source configurée : ajoutez votre clé Adzuna (gratuite) dans Paramètres.")

    uniques = {}
    for o in offres:  # supprime les doublons (même titre + même entreprise)
        uniques.setdefault((o.titre.lower().strip(), o.entreprise.lower().strip()), o)
    offres = list(uniques.values())
    journal(f"{len(offres)} offres uniques.")

    offres = filtrer(offres, reglages, avec_trajet=False)
    journal(f"{len(offres)} après filtres contrat et salaire.")

    if depart and r_dist(reglages):
        avant = len(offres)
        offres = [o for o in offres if o.lat is None or
                  geo.distance_km(depart["lat"], depart["lon"], o.lat, o.lon) <= reglages["rayon_km"]]
        journal(f"{len(offres)} à moins de {reglages['rayon_km']} km à vol d'oiseau ({avant - len(offres)} écartées).")

    if depart:
        a_calculer = [o for o in offres if o.lat is not None]
        journal(f"Calcul des temps de trajet ({reglages['transport']}) pour {len(a_calculer)} offres…")
        for i, o in enumerate(a_calculer, 1):
            if stop():
                break
            o.trajet_min, o.trajet_estime = geo.trajet_minutes(
                reglages["transport"], depart["lat"], depart["lon"], o.lat, o.lon, reglages.get("navitia_key", ""))
            if i % 20 == 0:
                journal(f"  {i}/{len(a_calculer)}")
        offres = filtrer(offres, reglages, avec_trajet=True)
        journal(f"{len(offres)} offres à moins de {reglages['trajet_max_min']} min.")

    journal("Calcul du score de pertinence avec le CV…")
    texte_cv = ""
    try:
        texte_cv = cv.lire_cv(reglages["cv_path"])
    except Exception as e:
        journal(f"  ⚠ CV illisible : {e}")
    cv.scorer(texte_cv, mots_cles.replace(";", " "), offres)
    offres.sort(key=lambda o: -o.score)
    return offres


def filtrer(offres: list[Offre], r: dict, avec_trajet=True) -> list[Offre]:
    garde = []
    contrats = set(r.get("contrats") or [])
    smin, smax = config.fourchette_annuelle(r)
    for o in offres:
        if contrats and o.contrat not in contrats:
            continue
        if smin or smax:
            haut = o.salaire_max or o.salaire_min
            bas = o.salaire_min or o.salaire_max
            if haut is None:
                if not r.get("garder_salaire_inconnu", True):
                    continue
            elif (smin and haut < smin * 0.99) or (smax and bas > smax):  # 1 % de tolérance (arrondis du SMIC)
                continue
        if avec_trajet and r.get("trajet_max_min") and o.trajet_min is not None and o.trajet_min > r["trajet_max_min"]:
            continue
        garde.append(o)
    return garde


def r_dist(r: dict) -> bool:
    return bool(r.get("rayon_km"))
