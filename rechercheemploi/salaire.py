"""Lecture des salaires écrits en texte (ex. « Mensuel de 2000.00 Euros à 2500.00 Euros sur 12 mois »)."""
import re

HEURES_AN = 1607  # durée légale annuelle


def _nombres(texte: str) -> list[float]:
    t = texte.replace(" ", " ").replace("\xa0", " ")
    t = re.sub(r"(\d)\s(\d{3})", r"\1\2", t)  # 30 000 -> 30000
    vals = []
    for m in re.finditer(r"\d+(?:[.,]\d+)?\s*[kK]?", t):
        s = m.group(0).strip()
        mult = 1000 if s[-1] in "kK" else 1
        s = s.rstrip("kK").replace(",", ".")
        try:
            vals.append(float(s) * mult)
        except ValueError:
            pass
    return vals


def annuel(texte: str) -> tuple[float | None, float | None]:
    """Renvoie (min, max) en brut annuel, ou (None, None) si le texte n'est pas exploitable."""
    if not texte:
        return None, None
    bas = texte.lower()
    nb_mois = 12.0
    m = re.search(r"sur\s+(\d+(?:[.,]\d+)?)\s*mois", bas)
    if m:
        nb_mois = float(m.group(1).replace(",", "."))
        bas_sans = bas[: m.start()] + bas[m.end():]
    else:
        bas_sans = bas
    vals = [v for v in _nombres(bas_sans) if v >= 5]
    if not vals:
        return None, None
    lo, hi = min(vals[:2]), max(vals[:2])
    if "horaire" in bas or "/h" in bas or "heure" in bas:
        f = HEURES_AN
    elif "mensuel" in bas or "/mois" in bas or "par mois" in bas:
        f = nb_mois
    elif "annuel" in bas or "/an" in bas or "par an" in bas:
        f = 1
    else:  # devine selon l'ordre de grandeur
        f = 1 if lo >= 10000 else (nb_mois if lo >= 500 else HEURES_AN)
    return round(lo * f), round(hi * f)
