"""Carte OpenStreetMap dans la fenêtre : fond de carte, trajet, départ et arrivée ; zoom et déplacement à la souris.

Règles des tuiles OpenStreetMap (https://operations.osmfoundation.org/policies/tiles/) : User-Agent clair, mention
visible, cache d'au moins 7 jours, 2 téléchargements à la fois, seulement les tuiles affichées (rien d'avance).
"""
import io
import math
import queue
import time
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor

import requests
from PIL import Image, ImageTk

from . import __version__, config

TUILE = 256
ZOOM_MIN, ZOOM_MAX = 5, 18
CACHE_S = 7 * 86400
_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
_ENTETES = {"User-Agent": f"RechercheEmploi/{__version__} (usage personnel)"}


def projeter(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    """Position en pixels dans le monde entier dessiné à ce zoom (projection Web Mercator)."""
    n = TUILE * 2 ** zoom
    s = math.sin(math.radians(max(-85.05, min(85.05, lat))))
    return (lon + 180) / 360 * n, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n


def cadrer(points: list, largeur: int, hauteur: int, marge: int = 28) -> tuple[int, float, float]:
    """(zoom, x, y) pour que tous les points tiennent dans la carte."""
    for zoom in range(16, ZOOM_MIN - 1, -1):
        xs, ys = zip(*(projeter(lat, lon, zoom) for lat, lon in points))
        if max(xs) - min(xs) <= max(1, largeur - 2 * marge) and max(ys) - min(ys) <= max(1, hauteur - 2 * marge):
            break
    return zoom, (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def _charger(z: int, x: int, y: int) -> bytes | None:
    """Image d'une tuile (disque, sinon Internet). Appelé dans un thread."""
    f = config.DATA_DIR / "tuiles" / str(z) / f"{x}_{y}.png"
    try:
        if f.exists() and time.time() - f.stat().st_mtime < CACHE_S:
            return f.read_bytes()
    except OSError:
        pass
    try:
        r = requests.get(_URL.format(z=z, x=x, y=y), headers=_ENTETES, timeout=15)
        if r.status_code == 200:
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(r.content)
            except OSError:
                pass
            return r.content
    except requests.RequestException:
        pass
    return f.read_bytes() if f.exists() else None  # hors ligne : une vieille tuile vaut mieux que rien


def nettoyer_cache(jours: int = 30) -> None:
    """Efface les tuiles que l'on n'a plus affichées depuis longtemps."""
    limite = time.time() - jours * 86400
    for f in (config.DATA_DIR / "tuiles").glob("*/*.png"):
        try:
            if f.stat().st_mtime < limite:
                f.unlink()
        except OSError:
            pass


class Carte(tk.Canvas):
    def __init__(self, parent, hauteur: int = 230, echelle: float = 1):
        self._k = echelle
        super().__init__(parent, height=round(hauteur * echelle), width=300, background="#E8E8E8", highlightthickness=1,
                         highlightbackground="#CCCCCC", cursor="fleur")
        self._images: dict = {}       # (z, x, y) -> PhotoImage
        self._demandees: set = set()
        self._echecs: dict = {}       # (z, x, y) -> heure : pas de nouvel essai avant une minute
        self._recues: queue.Queue = queue.Queue()
        self._executeur = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tuiles")
        self._voulues: frozenset = frozenset()
        self._vue = None              # (zoom, x, y) du centre
        self._message = ""
        self._depart = self._arrivee = None
        self._etapes: list = []
        self._a_cadrer = False
        self._souris = None
        self.bind("<Configure>", lambda e: self._cadrer() if self._a_cadrer else self._dessiner())
        self.bind("<ButtonPress-1>", lambda e: setattr(self, "_souris", (e.x, e.y)))
        self.bind("<B1-Motion>", self._deplacer)
        self.bind("<MouseWheel>", lambda e: self._zoomer(1 if e.delta > 0 else -1, e.x, e.y))
        self.after(100, self._pomper)
        self._executeur.submit(nettoyer_cache)

    # ------------------------------------------------------------ contenu
    def message(self, texte: str) -> None:
        """Pas de carte : seulement un texte."""
        self._vue, self._message, self._depart, self._arrivee, self._etapes = None, texte, None, None, []
        self._dessiner()

    def montrer(self, depart, arrivee, etapes=()) -> None:
        """`depart`, `arrivee` : (lat, lon) ou None ; `etapes` : voir itineraire.calculer."""
        self._message = ""
        self._depart, self._arrivee, self._etapes = depart, arrivee, list(etapes)
        self._a_cadrer = True
        self._cadrer()

    def _cadrer(self):
        points = [p for p in (self._depart, self._arrivee) if p] + [p for e in self._etapes for p in e["trace"]]
        if points and self.winfo_width() > 10:
            self._vue = cadrer(points, self.winfo_width(), self.winfo_height())
            if len(points) == 1:
                self._vue = (14, *projeter(*points[0], 14))
        self._dessiner()

    # ------------------------------------------------------------ souris
    def _deplacer(self, e):
        if self._vue and self._souris:
            z, x, y = self._vue
            self._vue = (z, x - (e.x - self._souris[0]), y - (e.y - self._souris[1]))
            self._souris, self._a_cadrer = (e.x, e.y), False
            self._dessiner()

    def _zoomer(self, sens: int, px=None, py=None):
        if not self._vue:
            return
        z, x, y = self._vue
        nz = max(ZOOM_MIN, min(ZOOM_MAX, z + sens))
        if nz != z:  # le point sous la souris reste en place
            dx = (px if px is not None else self.winfo_width() / 2) - self.winfo_width() / 2
            dy = (py if py is not None else self.winfo_height() / 2) - self.winfo_height() / 2
            f = 2.0 ** (nz - z)
            self._vue, self._a_cadrer = (nz, (x + dx) * f - dx, (y + dy) * f - dy), False
            self._dessiner()

    # ------------------------------------------------------------ dessin
    def _pomper(self):
        change = False
        while True:
            try:
                cle, contenu = self._recues.get_nowait()
            except queue.Empty:
                break
            self._demandees.discard(cle)
            try:
                image = Image.open(io.BytesIO(contenu)).convert("RGB") if contenu else None
            except OSError:
                image = None
            if image:
                if len(self._images) > 200:
                    self._images = {k: v for k, v in self._images.items() if k in self._voulues}
                self._images[cle] = ImageTk.PhotoImage(image, master=self)
            elif contenu is not None or cle in self._voulues:
                self._echecs[cle] = time.monotonic()
            change = True
        if change:
            self._dessiner()
        self.after(100, self._pomper)

    def _tache(self, cle):
        # tuile devenue inutile (l'utilisateur a déjà bougé la carte) : on ne la télécharge pas
        self._recues.put((cle, _charger(*cle) if cle in self._voulues else None))

    def _dessiner(self):
        self.delete("all")
        larg, haut = self.winfo_width(), self.winfo_height()
        if not self._vue:
            self.create_text(larg / 2, haut / 2, text=self._message, width=max(100, larg - 40), justify="center",
                             fill="#666666", font=("Segoe UI", 9))
            return
        z, cx, cy = self._vue
        ox, oy = cx - larg / 2, cy - haut / 2
        voulues = [(z, i, j) for i in range(int(ox // TUILE), int((ox + larg) // TUILE) + 1)
                   for j in range(int(oy // TUILE), int((oy + haut) // TUILE) + 1) if 0 <= i < 2 ** z and 0 <= j < 2 ** z]
        self._voulues = frozenset(voulues)
        for cle in voulues:
            if cle in self._images:
                self.create_image(cle[1] * TUILE - ox, cle[2] * TUILE - oy, image=self._images[cle], anchor="nw")
            elif cle not in self._demandees and time.monotonic() - self._echecs.get(cle, -99) > 60:
                self._demandees.add(cle)
                self._executeur.submit(self._tache, cle)

        def ecran(p):
            x, y = projeter(p[0], p[1], z)
            return x - ox, y - oy

        traces = [([c for p in e["trace"] for c in ecran(p)], e) for e in self._etapes if len(e["trace"]) > 1]
        for coords, e in traces:
            if e["mode"] != "WALK":
                self.create_line(*coords, fill="white", width=8, capstyle="round", joinstyle="round")
        for coords, e in traces:
            if e["mode"] == "WALK":
                self.create_line(*coords, fill=e["couleur"], width=3, dash=(3, 3))
            else:
                self.create_line(*coords, fill=e["couleur"], width=5, capstyle="round", joinstyle="round")
        for p, texte, fond in ((self._depart, "Départ", "#1a73e8"), (self._arrivee, "Offre", "#d93025")):
            if p:
                x, y = ecran(p)
                self.create_polygon(x, y, x - 6, y - 10, x + 6, y - 10, fill=fond, outline="white")
                self.create_oval(x - 8, y - 23, x + 8, y - 7, fill=fond, outline="white", width=2)
                self._etiquette(x, y - 32, texte, "white", fond)
        if any(c in self._echecs for c in voulues) and not any(c in self._images for c in voulues):
            self._etiquette(larg / 2, haut / 2, "Fond de carte indisponible (Internet ?)", "white", "#666666")
        for i, (signe, sens) in enumerate((("+", 1), ("−", -1))):
            k = self._k
            y = 8 + i * 24 * k
            nom = f"zoom{i}"
            self.create_rectangle(larg - 9 - 23 * k, y, larg - 9, y + 23 * k, fill="white", outline="#999999", tags=nom)
            self.create_text(larg - 9 - 11 * k, y + 11 * k, text=signe, font=("Segoe UI", 12, "bold"), tags=nom)
            self.tag_bind(nom, "<Button-1>", lambda e, s=sens: self._zoomer(s))
        self._mentions(larg, haut)

    def _etiquette(self, x, y, texte, couleur, fond):
        t = self.create_text(x, y, text=texte, fill=couleur, font=("Segoe UI", 8, "bold"))
        a, b, c, d = self.bbox(t)
        self.tag_lower(self.create_rectangle(a - 4, b - 1, c + 4, d + 1, fill=fond, outline=""), t)

    def _mentions(self, larg, haut):
        """Mentions obligatoires, cliquables."""
        x = larg - 5
        liens = [("© OpenStreetMap", "https://www.openstreetmap.org/copyright")]
        if any(e["arrets"] for e in self._etapes):
            liens.insert(0, ("Trajet : Transitous (sources)", "https://transitous.org/sources/"))
        for i, (texte, url) in enumerate(reversed(liens)):
            nom = f"mention{i}"
            t = self.create_text(x, haut - 4, text=texte, anchor="se", font=("Segoe UI", 7), fill="#0563C1", tags=nom)
            a, b, c, d = self.bbox(t)
            self.tag_lower(self.create_rectangle(a - 3, b, c + 3, d + 1, fill="white", outline="", tags=nom), t)
            self.tag_bind(nom, "<Button-1>", lambda e, u=url: webbrowser.open(u))
            x = a - 6

    def destroy(self):
        self._executeur.shutdown(wait=False, cancel_futures=True)
        super().destroy()
