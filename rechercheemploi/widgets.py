"""Petits éléments d'interface réutilisables : bulle d'aide, filtre de score, tri des tableaux."""
import tkinter as tk

from PIL import Image, ImageTk

from . import couleurs


class InfoBulle:
    """Texte affiché près de la souris. `montrer` est sans effet si le même texte est déjà affiché."""

    def __init__(self, widget: tk.Misc):
        self.widget = widget
        self._fenetre = self._attente = None
        self._texte = ""

    def montrer(self, texte: str, x: int, y: int) -> None:
        if texte == self._texte:
            return
        self.cacher()
        self._texte = texte
        if texte:
            self._attente = self.widget.after(400, lambda: self._ouvrir(texte, x, y))

    def _ouvrir(self, texte, x, y):
        self._attente = None
        f = self._fenetre = tk.Toplevel(self.widget)
        f.wm_overrideredirect(True)
        f.wm_geometry(f"+{x + 12}+{y + 18}")
        tk.Label(f, text=texte, background="#FFFFE1", relief="solid", borderwidth=1, padx=6, pady=3,
                 justify="left", wraplength=340).pack()

    def cacher(self) -> None:
        self._texte = ""
        if self._attente:
            self.widget.after_cancel(self._attente)
        if self._fenetre:
            self._fenetre.destroy()
        self._attente = self._fenetre = None


class FiltreScore(tk.Canvas):
    """Barre rouge -> vert foncé avec deux poignées : garde les scores entre les deux."""
    MARGE, HAUT, EPAIS = 14, 5, 10

    def __init__(self, parent, mini: int, maxi: int, change, largeur: int = 210):
        super().__init__(parent, width=largeur, height=36, highlightthickness=0, cursor="hand2",
                         background="#F0F0F0")
        self.long = largeur - 2 * self.MARGE
        self.change = change
        self.valeurs = [mini, maxi]
        self._tenue = 0
        im = Image.new("RGB", (self.long, self.EPAIS))
        for x in range(self.long):
            im.paste(couleurs.rvb(100 * x / (self.long - 1)), (x, 0, x + 1, self.EPAIS))
        self._barre = ImageTk.PhotoImage(im, master=self)
        self.bind("<Button-1>", self._prendre)
        self.bind("<B1-Motion>", self._glisser)
        self._dessiner()

    def _x(self, v):
        return self.MARGE + v / 100 * self.long

    def _valeur(self, x):
        return max(0, min(100, round((x - self.MARGE) / self.long * 100)))

    def _dessiner(self):
        self.delete("all")
        self.create_image(self.MARGE, self.HAUT, image=self._barre, anchor="nw")
        a, b = map(self._x, self.valeurs)
        bas = self.HAUT + self.EPAIS
        for x1, x2 in ((self.MARGE, a), (b, self.MARGE + self.long)):  # partie écartée : grisée
            if x2 > x1:
                self.create_rectangle(x1, self.HAUT, x2, bas, fill="#DADADA", outline="")
        for v, x in zip(self.valeurs, (a, b)):
            self.create_rectangle(x - 4, self.HAUT - 3, x + 4, bas + 3, fill="white", outline="#444444")
        ta, tb = a, b
        if tb - ta < 24:  # nombres trop proches : on les écarte
            milieu = min(max((ta + tb) / 2, self.MARGE + 12), self.MARGE + self.long - 12)
            ta, tb = milieu - 12, milieu + 12
        for v, x in zip(self.valeurs, (ta, tb)):
            self.create_text(x, bas + 11, text=str(v), font=("Segoe UI", 8), fill="#333333")

    def _prendre(self, e):
        v = self._valeur(e.x)
        a, b = self.valeurs
        self._tenue = (0 if v < a else 1) if a == b else (0 if abs(v - a) <= abs(v - b) else 1)
        self._glisser(e)

    def _glisser(self, e):
        v = self._valeur(e.x)
        a, b = self.valeurs
        self.fixer(*((min(v, b), b) if self._tenue == 0 else (a, max(v, a))))

    def fixer(self, mini: int, maxi: int) -> None:
        if [mini, maxi] != self.valeurs:
            self.valeurs = [mini, maxi]
            self._dessiner()
            self.change(mini, maxi)


def ordonner(ids: list, valeurs: dict, inverse: bool, en_bas=()) -> list:
    """Ordre d'affichage : lignes triées, cases vides à la fin, puis les lignes `en_bas` (offres masquées)."""
    def trier(liste):
        pleines = [i for i in liste if valeurs.get(i) not in (None, "")]
        vides = [i for i in liste if valeurs.get(i) in (None, "")]
        return sorted(pleines, key=lambda i: valeurs[i], reverse=inverse) + vides
    en_bas = set(en_bas)
    return trier([i for i in ids if i not in en_bas]) + trier([i for i in ids if i in en_bas])
