"""Couleur d'un score : rouge (0) -> orange -> jaune -> vert clair -> vert foncé (100)."""
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

_ETAPES = [(0, (200, 0, 0)), (30, (240, 110, 20)), (50, (250, 205, 40)), (70, (125, 195, 70)), (100, (0, 90, 30))]


def rvb(score: float) -> tuple[int, int, int]:
    s = min(100.0, max(0.0, float(score)))
    for (a, ca), (b, cb) in zip(_ETAPES, _ETAPES[1:]):
        if s <= b:
            t = (s - a) / (b - a)
            return tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))
    return _ETAPES[-1][1]


def _hexa(c) -> str:
    return "#%02x%02x%02x" % tuple(c)


def couleur(score: float) -> str:
    return _hexa(rvb(score))


def _luminance(c) -> float:
    lin = [(v / 255 / 12.92) if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def texte_sur(fond) -> str:
    """Noir ou blanc : celui qui se lit le mieux sur ce fond (« #rrggbb » ou (r, v, b))."""
    if isinstance(fond, str):
        fond = tuple(int(fond.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    lum = _luminance(fond)
    return "#ffffff" if 1.05 / (lum + 0.05) >= (lum + 0.05) / 0.05 else "#000000"


def _police(taille: int):
    for nom in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(nom, taille)
        except OSError:
            pass
    return ImageFont.load_default(taille)


@lru_cache(maxsize=256)
def pastille(score: int, pale: bool = False, largeur: int = 40, hauteur: int = 18,
             estompe: int = 235) -> Image.Image:
    """Image du score : rectangle arrondi coloré avec le nombre. `pale` : offre masquée, écartée ou expirée,
    mélangée au gris `estompe` (clair ou foncé selon le mode)."""
    fond = rvb(score)
    if pale:
        fond = tuple(round(v + (estompe - v) * 0.65) for v in fond)
    k = 4  # dessinée 4 fois plus grande puis réduite : bords lisses
    im = Image.new("RGBA", (largeur * k, hauteur * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, largeur * k - 1, hauteur * k - 1), radius=round(hauteur * 7 / 18) * k, fill=fond + (255,))
    d.text((largeur * k / 2, hauteur * k / 2), str(score), font=_police(round(hauteur * 13 / 18) * k), anchor="mm",
           fill=("#777777" if estompe > 128 else "#A8ADB5") if pale else texte_sur(fond))
    return im.resize((largeur, hauteur), Image.Resampling.LANCZOS)
