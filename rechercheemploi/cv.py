"""Lecture du CV (PDF, Word, texte). Le score de pertinence est dans pertinence.py."""
import re
import unicodedata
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
