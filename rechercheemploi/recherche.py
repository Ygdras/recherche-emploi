"""Enchaîne : recherche sur les sources, trajets, score, filtres."""
from concurrent.futures import ThreadPoolExecutor

import requests

from . import geo, cv, config, pertinence, reclassement_ia
from .models import Offre
from .sources import francetravail, francetravail_site, adzuna, bot, choisir_service_public, entreprises, meteojob


def lire_cv(reglages: dict, journal=print) -> str:
    try:
        return cv.lire_cv(reglages.get("cv_path", ""))
    except Exception as e:  # noqa: BLE001 - fichier abîmé, protégé…
        journal(f"⚠ CV illisible ({e.__class__.__name__}) : le score se base sur les mots-clés seuls.")
        return ""


# ------------------------------------------------------------------ sources
def _sources(r: dict, mots_cles: str, depart: dict | None, stop, jours_max: int) -> list[tuple]:
    """[(nom, fonction(journal) -> offres)] pour chaque source activée."""
    termes = [t.strip() for t in mots_cles.split(";") if t.strip()]
    rayon = r["rayon_km"]
    sources = []

    def par_terme(chercher):
        """Un échec sur un mot-clé n'empêche pas d'essayer les suivants."""
        def f(journal):
            res = []
            for terme in termes:
                if stop():
                    break
                try:
                    trouvees = chercher(terme, journal)
                    journal(f"« {terme} » : {len(trouvees)} offres")
                    res += trouvees
                except Exception as e:  # noqa: BLE001
                    journal(f"✖ « {terme} » : {e}")
            return res
        return f

    cle_ft = r["ft_client_id"] and r["ft_client_secret"]
    if cle_ft:
        sources.append(("France Travail", par_terme(lambda terme, journal: francetravail.FranceTravail(
            r["ft_client_id"], r["ft_client_secret"]).rechercher(terme, depart["insee"] if depart else "", rayon))))
    if r["adzuna_app_id"] and r["adzuna_app_key"]:
        quota = adzuna.Quota(r)

        def chercher_adzuna(journal):
            avant = quota.utilises()["jour"]
            res = par_terme(lambda terme, j: adzuna.rechercher(
                r["adzuna_app_id"], r["adzuna_app_key"], terme, depart["ville"] if depart else "", rayon,
                jours_max=jours_max, quota=quota, journal=j))(journal)
            reste = quota.restants()
            journal(f"{quota.utilises()['jour'] - avant} appel(s) utilisé(s), il en reste {reste['jour']} aujourd'hui "
                    f"et {reste['mois']} ce mois-ci.")
            return res
        sources.append(("Adzuna", chercher_adzuna))
    if r.get("ft_site") and not cle_ft:  # inutile avec l'API officielle, plus complète
        sources.append(("France Travail (site)", lambda journal: francetravail_site.rechercher(
            mots_cles, depart, rayon, journal=journal, stop=stop, jours_max=jours_max)))
    if r.get("csp_site"):
        sources.append(("Service public", lambda journal: choisir_service_public.rechercher(
            mots_cles, depart, rayon, journal=journal, stop=stop, jours_max=jours_max)))
    if r.get("meteojob_site"):
        sources.append(("Meteojob", lambda journal: meteojob.rechercher(
            mots_cles, depart, journal=journal, stop=stop, jours_max=jours_max)))
    for nom in entreprises.SITES:
        if nom in (r.get("entreprises") or []):
            sources.append((nom, lambda journal, nom=nom: entreprises.rechercher(
                nom, mots_cles, depart, rayon, journal=journal, stop=stop, jours_max=jours_max)))
    if r.get("bot_urls"):  # un seul passage pour tous les mots-clés
        sources.append(("Bot", lambda journal: bot.rechercher(
            r["bot_urls"], mots_cles, journal=journal, stop=stop, jours_max=jours_max)))
    return sources


def _interroger_sources(sources: list[tuple], journal) -> list[Offre]:
    """Toutes les sources en même temps. Une source en panne n'arrête pas les autres ; ordre des résultats stable."""
    def une(nom, chercher):
        def dire(m):
            journal(f"[{nom}] {m.strip()}")
        try:
            return chercher(dire)
        except Exception:  # noqa: BLE001 - page inattendue, réseau coupé…
            dire("✖ lecture impossible cette fois-ci.")
            return []

    if not sources:
        return []
    journal(f"Recherche sur {len(sources)} source(s) en même temps : {', '.join(n for n, _ in sources)}…")
    with ThreadPoolExecutor(max_workers=len(sources)) as executeur:
        return [o for res in executeur.map(lambda s: une(*s), sources) for o in res]


def lancer(reglages: dict, journal=print, stop=lambda: False, jours_max: int = 30,
           avis_ia: dict | None = None) -> list[Offre]:
    """`avis_ia` : avis déjà donnés par l'IA {clé de l'offre: (pertinente, raison)}, pour ne pas les redemander."""
    if not config.source_configuree(reglages):
        raise ValueError("Aucune source configurée : ajoutez votre clé Adzuna (gratuite), cochez un site public "
                         "ou indiquez des pages à surveiller par le bot dans Paramètres.")
    texte_cv = lire_cv(reglages, journal)
    mots_cles = reglages["mots_cles"].strip()
    if not mots_cles:
        mots_cles = pertinence.termes_proposes(texte_cv)
        if not mots_cles:
            raise ValueError("Indiquez au moins un métier ou un mot-clé (le CV ne permet pas d'en proposer).")
        journal(f"Pas de mots-clés : recherche avec les métiers du CV ({mots_cles}).")
        reglages = {**reglages, "mots_cles": mots_cles}
    try:
        depart = geo.geocoder(reglages["adresse"]) if reglages["adresse"] else None
    except requests.RequestException as e:
        raise ValueError("Recherche impossible : vérifiez votre connexion Internet, puis réessayez.") from e
    if reglages["adresse"] and not depart:
        journal("⚠ Adresse de départ introuvable : pas de calcul de trajet.")
    offres = _interroger_sources(_sources(reglages, mots_cles, depart, stop, jours_max), journal)

    offres, fusions = fusionner_doublons(offres)
    journal(f"{len(offres)} offres uniques" + (f" ({fusions} doublon(s) entre sources fusionné(s))." if fusions else "."))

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
    p = pertinence.profil(texte_cv, mots_cles)
    if p.avec_cv:
        journal(f"  Profil du CV : métiers {', '.join(p.metiers) or 'non reconnus'} ; "
                f"{len(p.elements)} compétences, outils, diplômes ou langues reconnus.")
    pertinence.evaluer(p, offres)
    for o in offres:
        if avis_ia and o.cle in avis_ia:
            o.ia_pertinent, o.ia_raison = avis_ia[o.cle]
    if reglages.get("ia_reclasser") and reglages.get("anthropic_api_key") and not stop():
        try:
            reclassement_ia.reclasser(offres, reglages, texte_cv, journal=journal, stop=stop)
        except Exception:  # noqa: BLE001 - l'IA est un plus : sans elle, la recherche aboutit quand même
            journal("  ✖ IA : avis impossible cette fois-ci, les offres gardent leur score.")
    seuil = reglages.get("seuil_pertinence", 40)
    ecartees = sum(1 for o in offres if pertinence.ecartee(o, seuil, reglages.get("mots_exclus", "")))
    if ecartees:
        journal(f"{ecartees} offre(s) écartée(s) : pertinence trop faible ou mot exclu (masquées, pas supprimées).")
    offres.sort(key=lambda o: -o.score)
    return offres


def recalculer(reglages: dict, offres: list[Offre]) -> None:
    """Nouveau score pour des offres déjà enregistrées (CV ou mots-clés changés). Sans Internet ; avis IA gardés."""
    pertinence.recharger()  # le dictionnaire personnel a pu changer
    pertinence.evaluer(pertinence.profil(lire_cv(reglages, lambda m: None), reglages.get("mots_cles", "")), offres)


# ------------------------------------------------------------------ doublons
_SEXE = {"h", "f", "x", "hf", "fh", "hfx", "fhx", "e"}             # « (H/F) », « F/H/X », « agent(e) »
_FORMES = {"sas", "sasu", "sarl", "sa", "eurl", "sci", "scop", "snc", "groupe", "group", "france"}
_PAS_VILLE = {"france", "cedex", "ile", "de", "la", "le", "les", "d", "l"}


def _titre(o: Offre) -> tuple:
    return tuple(m for m in pertinence.racines(o.titre, vides=True) if m not in _SEXE)


def _entreprise(o: Offre) -> str:
    return " ".join(m for m in pertinence.normaliser(o.entreprise).split() if m not in _FORMES)


def _ville(o: Offre) -> frozenset:
    """« 93 - Bobigny », « 93000 Bobigny », « Bobigny, Seine-Saint-Denis » -> mots de la ville."""
    return frozenset(m for m in pertinence.normaliser(o.lieu).split() if not m.isdigit() and m not in _PAS_VILLE)


def _meme_lieu(a: frozenset, b: frozenset) -> bool:
    return bool(a) and bool(b) and (a <= b or b <= a)


def _completude(o: Offre) -> tuple:
    remplis = sum(bool(x) for x in (o.entreprise, o.lieu, o.salaire_min, o.email_contact, o.date_publication,
                                    o.lat is not None, o.contrat != "Autre", o.contrat_detail, o.url))
    return remplis + min(len(o.description), 3000) / 500, len(o.description)


def fusionner_doublons(offres: list[Offre]) -> tuple[list[Offre], int]:
    """Même offre vue sur plusieurs sources : même titre et même entreprise (sans accents, casse, « H/F »,
    « SAS »…) et même ville. On garde la version la plus complète, complétée par les autres (salaire, contact…).
    Une entreprise absente n'est rapprochée que si la ville est connue des deux côtés."""
    groupes: list[list[Offre]] = []
    index: dict[tuple, list[list[Offre]]] = {}
    for o in offres:
        t, e, v = _titre(o), _entreprise(o), _ville(o)
        place = None
        for g in index.get(t, []):
            ref = g[0]
            re_, rv = _entreprise(ref), _ville(ref)
            if e == re_ and (_meme_lieu(v, rv) or (not v and not rv)):
                place = g
            elif (not e or not re_) and _meme_lieu(v, rv):
                place = g
            if place:
                break
        if place is None:
            place = []
            groupes.append(place)
            index.setdefault(t, []).append(place)
        place.append(o)
    res = []
    for g in groupes:
        g.sort(key=_completude, reverse=True)
        garde = g[0]
        for autre in g[1:]:  # on comble les trous de la version gardée
            for champ in ("entreprise", "lieu", "salaire_texte", "email_contact", "date_publication", "contrat_detail"):
                if not getattr(garde, champ) and getattr(autre, champ):
                    setattr(garde, champ, getattr(autre, champ))
            if garde.salaire_min is None and autre.salaire_min is not None:
                garde.salaire_min, garde.salaire_max = autre.salaire_min, autre.salaire_max
            if garde.lat is None and autre.lat is not None:
                garde.lat, garde.lon = autre.lat, autre.lon
            if garde.contrat == "Autre":
                garde.contrat = autre.contrat
        res.append(garde)
    return res, len(offres) - len(res)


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
