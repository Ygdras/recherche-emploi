"""Pertinence CV / offre : profil tiré du CV, score de 0 à 100 qui ne dépend que de l'offre, offres écartées.

Le score ne compare plus les offres entre elles : une même offre a toujours le même score, ce qui permet un seuil
(« Pertinence minimale »). Il combine :
- l'intitulé du poste (le plus important) : proche des mots-clés recherchés ou des métiers du CV ;
- les compétences, outils, diplômes et langues demandés par l'offre et présents dans le CV ;
- les autres mots de l'offre que l'on retrouve dans le CV.
Les synonymes et le féminin des métiers viennent de pertinence.json (modifiable).
"""
import json
import re
import sys
import unicodedata
from functools import lru_cache
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .cv import MOTS_VIDES

_DICO: dict | None = None
_SEPARATEURS = re.compile(r"[;,\n]")


def fichier_dictionnaire() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))  # .exe PyInstaller ou sources
    return base / "rechercheemploi" / "pertinence.json"


def fichier_personnel() -> Path:
    """Dictionnaire de l'utilisateur, ajouté à celui du programme (une mise à jour du programme ne l'écrase pas)."""
    return config.DATA_DIR / "mon_dictionnaire.json"


def creer_fichier_personnel() -> Path:
    f = fichier_personnel()
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        modele = {
            "_aide": "Vos ajouts au dictionnaire du programme. Exemple de métier (groupe de synonymes) : "
                     "[\"agent de tri\", \"trieur\", \"agent de quai\"]. Exemple de compétence : "
                     "\"tri postal\": [\"tri postal\", \"tri du courrier\"]. Accents et féminin sont gérés. "
                     "Enregistrez, puis cliquez sur « Recalculer les scores ».",
            "metiers": [], "mots_generiques": [], "competences": {}, "outils": {}, "diplomes": {}, "langues": {}}
        f.write_text(json.dumps(modele, ensure_ascii=False, indent=1), encoding="utf-8")
    return f


def dictionnaire() -> dict:
    global _DICO
    if _DICO is None:
        d = json.loads(fichier_dictionnaire().read_text(encoding="utf-8"))
        try:
            perso = json.loads(fichier_personnel().read_text(encoding="utf-8"))
        except (OSError, ValueError):  # absent, ou mal écrit : on garde le dictionnaire du programme
            perso = {}
        for cle, valeur in perso.items():
            if isinstance(valeur, list) and isinstance(d.get(cle), list):
                d[cle] = d[cle] + valeur
            elif isinstance(valeur, dict) and isinstance(d.get(cle), dict):
                d[cle] = {**d[cle], **valeur}
        _DICO = d
    return _DICO


def recharger() -> None:
    """Relit les dictionnaires (après une modification du fichier personnel)."""
    global _DICO
    _DICO = None
    _generiques.cache_clear()
    _dico_racines.cache_clear()


# ------------------------------------------------------------------ mots
def normaliser(texte: str) -> str:
    """Sans accents, ni majuscules, ni ponctuation."""
    t = unicodedata.normalize("NFD", (texte or "").lower().replace("œ", "oe").replace("æ", "ae"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"\bbac\s*\+\s*(\d)", r"bac+\1", t)  # « Bac + 2 » -> bac+2
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", t).split())


_VIDES = {normaliser(m) for m in MOTS_VIDES} | {"des", "les", "pour", "aux", "une", "sur", "dans", "avec"}
_GARDES = {"rh", "it", "ia", "bi", "ux", "ui", "vl", "pl", "rp"}  # mots courts qui ont un sens


def racine(m: str) -> str:
    """Masculin singulier approché : assistantes -> assistant, serveuse -> serveur, chargée -> charg."""
    if len(m) > 4 and m[-1] in "sx":
        m = m[:-1]
    for fin, remplace in (("trice", "teur"), ("euse", "eur"), ("ienne", "ien"), ("ive", "if")):
        if m.endswith(fin) and len(m) > len(fin) + 2:
            return m[:-len(fin)] + remplace
    while m.endswith("e") and len(m) > 4:
        m = m[:-1]
    return m


def racines(texte: str, vides: bool = False) -> list[str]:
    """Mots du texte simplifiés ; sans les mots vides (« de », « offre »…) sauf si `vides`."""
    res = []
    for m in normaliser(texte).split():
        if not vides and ((len(m) < 3 and m not in _GARDES) or m in _VIDES or m.isdigit()):
            continue
        res.append(racine(m))
    return res


def contient(texte_r: list[str], expression_r: list[str], ecart: int = 2) -> bool:
    """Les mots de l'expression apparaissent dans l'ordre, à `ecart` mots au plus les uns des autres."""
    if not expression_r:
        return False
    for i, m in enumerate(texte_r):
        if m != expression_r[0]:
            continue
        pos, ok = i, True
        for suivant in expression_r[1:]:
            fenetre = texte_r[pos + 1:pos + 2 + ecart]
            if suivant not in fenetre:
                ok = False
                break
            pos += 1 + fenetre.index(suivant)
        if ok:
            return True
    return False


def _poids(m: str) -> float:
    return 0.4 if m in _generiques() else 1.0


@lru_cache(maxsize=1)
def _generiques() -> frozenset[str]:
    return frozenset(racine(normaliser(m)) for m in dictionnaire()["mots_generiques"])


@lru_cache(maxsize=1)
def _dico_racines() -> dict[str, list[tuple[str, list[list[str]]]]]:
    """Le dictionnaire, mots déjà simplifiés (calculé une seule fois)."""
    d = dictionnaire()
    res = {cat: [(nom, [racines(v) for v in variantes]) for nom, variantes in d[cat].items()]
           for cat in ("competences", "outils", "langues")}
    res["diplomes"] = [(nom, [racines(v) for v in x["variantes"]]) for nom, x in d["diplomes"].items()]
    res["metiers"] = [(g[0], [racines(v) for v in g]) for g in d["metiers"]]
    return res


# ------------------------------------------------------------------ profil
@dataclass
class Profil:
    intitules: list = field(default_factory=list)    # (libellé, racines, poids) : mots-clés puis métiers du CV
    metiers: list = field(default_factory=list)      # métiers occupés, d'après le CV (noms du dictionnaire)
    competences: set = field(default_factory=set)
    outils: set = field(default_factory=set)
    diplomes: set = field(default_factory=set)
    langues: set = field(default_factory=set)
    niveau: int = 0                                   # plus haut niveau de diplôme du CV
    vocabulaire: set = field(default_factory=set)    # tous les mots du CV
    avec_cv: bool = False

    @property
    def elements(self) -> set:
        return self.competences | self.outils | self.diplomes | self.langues


def _groupes_metiers() -> list[tuple[str, list[list[str]]]]:
    return _dico_racines()["metiers"]


def _elements(texte_r: list[str]) -> dict[str, set]:
    """Compétences, outils, diplômes et langues du dictionnaire présents dans un texte."""
    return {cat: {nom for nom, variantes in groupes if any(contient(texte_r, v) for v in variantes)}
            for cat, groupes in _dico_racines().items() if cat != "metiers"}


def metiers_du_texte(texte: str) -> list[str]:
    """Métiers du dictionnaire cités dans le texte, du plus cité au moins cité."""
    texte_r = racines(texte)
    trouves = []
    for nom, variantes in _groupes_metiers():
        n = sum(_occurrences(texte_r, v) for v in variantes)
        if n:
            trouves.append((-n, nom))
    return [nom for _, nom in sorted(trouves)]


def _occurrences(texte_r: list[str], expr: list[str]) -> int:
    if not expr:
        return 0
    return sum(1 for i in range(len(texte_r) - len(expr) + 1) if texte_r[i:i + len(expr)] == expr)


def termes(mots_cles: str) -> list[str]:
    return [t.strip() for t in (mots_cles or "").split(";") if t.strip()]


def profil(texte_cv: str, mots_cles: str) -> Profil:
    p = Profil(avec_cv=bool((texte_cv or "").strip()))
    for t in termes(mots_cles):
        if racines(t):
            p.intitules.append((t, racines(t), 1.0))
    if p.avec_cv:
        cv_r = racines(texte_cv)
        p.metiers = metiers_du_texte(texte_cv)
        for nom in p.metiers:
            p.intitules.append((nom, racines(nom), 0.85))  # un métier déjà fait compte un peu moins que la recherche
        el = _elements(cv_r)
        p.competences, p.outils, p.diplomes, p.langues = el["competences"], el["outils"], el["diplomes"], el["langues"]
        niveaux = dictionnaire()["diplomes"]
        p.niveau = max([niveaux[d]["niveau"] for d in p.diplomes] + [0])
        p.vocabulaire = set(cv_r)
    return p


def termes_proposes(texte_cv: str, maximum: int = 5) -> str:
    """Termes de recherche tirés du CV (« agent d'accueil; secrétaire »), vide si rien n'est reconnu."""
    return "; ".join(metiers_du_texte(texte_cv)[:maximum])


# ------------------------------------------------------------------ score
def _synonymes(intitule_r: list[str]) -> list[list[str]]:
    """L'intitulé et, s'il est dans un groupe du dictionnaire, tous ses synonymes."""
    res = [intitule_r]
    for _, variantes in _groupes_metiers():
        if any(v == intitule_r for v in variantes):
            res += [v for v in variantes if v and v != intitule_r]
    return res


def _proximite_titre(titre: str, p: Profil) -> tuple[float, str]:
    titre_r = set(racines(titre))
    meilleur, libelle = 0.0, ""
    for nom, intitule_r, poids in p.intitules:
        for variante in _synonymes(intitule_r):
            total = sum(_poids(m) for m in variante)
            commun = sum(_poids(m) for m in variante if m in titre_r)
            valeur = poids * commun / total if total else 0.0
            if valeur > meilleur:
                meilleur, libelle = valeur, nom
    return meilleur, libelle


def evaluer(p: Profil, offres: list) -> None:
    """Remplit score (0-100), mots_communs, manquantes et pourquoi de chaque offre."""
    d = dictionnaire()["diplomes"]
    for o in offres:
        texte_r = racines(f"{o.titre} {o.description}")
        t, libelle = _proximite_titre(o.titre, p)
        demandes = _elements(texte_r)
        communs = (demandes["competences"] & p.competences) | (demandes["outils"] & p.outils) | \
                  (demandes["langues"] & p.langues)
        manquantes = (demandes["competences"] - p.competences) | (demandes["outils"] - p.outils) | \
                     (demandes["langues"] - p.langues)
        for dip in demandes["diplomes"]:  # un diplôme plus élevé que celui demandé convient
            requis = d[dip]["niveau"]
            ok = dip in p.diplomes or (requis and p.niveau >= requis)
            (communs if ok else manquantes).add(dip)
        n_demandes = len(communs) + len(manquantes)

        mots_offre = set(texte_r) - _generiques()
        vocab = len(mots_offre & p.vocabulaire) / len(mots_offre) if len(mots_offre) >= 5 else 0.0
        vocab = min(1.0, vocab / 0.6)  # jamais tous les mots en commun : 60 % suffit pour le maximum

        if not p.avec_cv:
            score = 100 * t
        elif n_demandes:
            score = 100 * (0.55 * t + 0.30 * len(communs) / n_demandes + 0.15 * vocab)
        else:
            score = 100 * (0.70 * t + 0.30 * vocab)
        o.score = float(round(score))
        o.mots_communs = sorted(communs)
        o.manquantes = sorted(manquantes)

        raisons = []
        if t >= 0.99:
            raisons.append(f"intitulé proche de « {libelle} »")
        elif t >= 0.3:
            raisons.append(f"intitulé en partie proche de « {libelle} »")
        else:
            raisons.append("intitulé éloigné de votre recherche")
        if communs:
            raisons.append("en commun avec le CV : " + ", ".join(o.mots_communs[:6]))
        if not p.avec_cv:
            raisons.append("pas de CV joint : score sur les mots-clés seuls")
        o.pourquoi = " ; ".join(raisons)


# ------------------------------------------------------------------ offres écartées
def liste_mots(texte: str) -> list[str]:
    return [m.strip() for m in _SEPARATEURS.split(texte or "") if m.strip()]


def mot_exclu(titre: str, mots_exclus: str) -> str:
    """Le premier mot à exclure présent dans le titre (« commercial », « nuit »), ou vide."""
    titre_r = racines(titre, vides=True)
    for m in liste_mots(mots_exclus):
        if contient(titre_r, racines(m, vides=True), ecart=0):
            return m
    return ""


def ecartee(o, seuil: float, mots_exclus: str = "") -> str:
    """Pourquoi l'offre est écartée (masquée de la liste), ou vide si elle est gardée."""
    m = mot_exclu(o.titre, mots_exclus)
    if m:
        return f"mot exclu « {m} » dans le titre"
    if o.ia_pertinent is False:
        return f"écartée par l'IA ({o.ia_raison})" if o.ia_raison else "écartée par l'IA"
    if o.ia_pertinent is None and o.score < seuil:
        return f"pertinence {int(o.score)} sous le minimum ({int(seuil)})"
    return ""


def zone_grise(o, seuil: float) -> bool:
    """Offre proche du seuil : c'est là qu'un avis de l'IA change quelque chose."""
    return seuil - 15 <= o.score < seuil + 10
