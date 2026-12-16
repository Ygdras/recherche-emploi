"""Lecture du CV (PDF, Word, texte) et score de pertinence CV / offre."""
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

MOTS_VIDES = set("""
a au aux avec ce ces dans de des du elle en et eux il je la le les leur lui ma mais me meme mes moi mon ne nos notre
nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos votre vous c d j l m n s t y
ete etre avoir fait faire sont est sera serait etes etait plus tres bien tout tous toute toutes autre autres ainsi
afin dont cette cet chez entre sans sous vers selon lors egalement aussi comme si deja leurs non oui ans an mois
poste postes offre offres profil missions mission recherche recherchons rejoindre equipe entreprise societe nous vous
candidat candidature emploi travail h f hf cdi cdd temps plein partiel experience experiences souhaitee souhaite
the and for with you your our are will job
""".split())


def lire_cv(chemin: str) -> str:
    p = Path(chemin)
    if not chemin or not p.exists():
        return ""
    ext = p.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        return "\n".join((page.extract_text() or "") for page in PdfReader(str(p)).pages)
    if ext == ".docx":
        import docx
        d = docx.Document(str(p))
        textes = [para.text for para in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                textes += [c.text for c in row.cells]
        return "\n".join(textes)
    return p.read_text(encoding="utf-8", errors="ignore")


def _sans_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def mots(texte: str) -> list[str]:
    t = _sans_accents((texte or "").lower())
    return [m for m in re.findall(r"[a-z0-9+#]{2,}", t) if m not in MOTS_VIDES and not m.isdigit()]


def scorer(texte_cv: str, mots_cles: str, offres: list) -> None:
    """Attribue à chaque offre un score de 0 à 100 et la liste des mots communs avec le CV."""
    profil = mots(texte_cv) + mots(mots_cles) * 3  # les mots-clés saisis comptent davantage
    if not profil or not offres:
        for o in offres:
            o.score, o.mots_communs = 0.0, []
        return
    docs = [Counter(mots(f"{o.titre} {o.titre} {o.description}")) for o in offres]
    n = len(docs) + 1
    df = Counter()
    for d in docs + [Counter(profil)]:
        df.update(d.keys())
    idf = {m: math.log((n + 1) / (c + 0.5)) for m, c in df.items()}

    def vecteur(c: Counter) -> dict:
        v = {m: (1 + math.log(k)) * idf.get(m, 0) for m, k in c.items()}
        norme = math.sqrt(sum(x * x for x in v.values())) or 1
        return {m: x / norme for m, x in v.items()}

    vp = vecteur(Counter(profil))
    cles = set(mots(mots_cles))
    bruts = []
    for o, d in zip(offres, docs):
        vo = vecteur(d)
        sim = sum(x * vo.get(m, 0) for m, x in vp.items())
        titre = set(mots(o.titre))
        bonus = 0.15 * (len(cles & titre) / len(cles)) if cles else 0
        bruts.append(sim + bonus)
        communs = sorted((m for m in vo if m in vp), key=lambda m: -(vo[m] * vp[m]))
        o.mots_communs = communs[:6]
    haut = max(bruts) or 1
    for o, b in zip(offres, bruts):
        o.score = round(100 * b / haut)
