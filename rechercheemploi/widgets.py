"""Petits éléments d'interface réutilisables : bulle d'aide, filtre de score, tri des tableaux."""
import tkinter as tk
from tkinter import ttk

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
        tk.Label(f, text=texte, background="#FFFFE1", foreground="#000000", relief="solid", borderwidth=1, padx=6, pady=3,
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

    def __init__(self, parent, mini: int, maxi: int, change, largeur: int = 210, echelle: float = 1):
        self.k = echelle
        self.MARGE, self.HAUT, self.EPAIS = (round(v * echelle) for v in (14, 5, 10))
        largeur = round(largeur * echelle)
        self._gris, self._encre = "#DADADA", "#333333"
        super().__init__(parent, width=largeur, height=round(36 * echelle), highlightthickness=0, cursor="hand2",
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

    def colorer(self, c: dict) -> None:
        self.configure(background=c["fond"])
        self._gris, self._encre = c["masquee"], c["texte"]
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
                self.create_rectangle(x1, self.HAUT, x2, bas, fill=self._gris, outline="")
        for v, x in zip(self.valeurs, (a, b)):
            self.create_rectangle(x - 4 * self.k, self.HAUT - 3, x + 4 * self.k, bas + 3, fill="white", outline="#444444")
        ta, tb = a, b
        ecart = 12 * self.k
        if tb - ta < 2 * ecart:  # nombres trop proches : on les écarte
            milieu = min(max((ta + tb) / 2, self.MARGE + ecart), self.MARGE + self.long - ecart)
            ta, tb = milieu - ecart, milieu + ecart
        for v, x in zip(self.valeurs, (ta, tb)):
            self.create_text(x, bas + 11 * self.k, text=str(v), font=("Segoe UI", 8), fill=self._encre)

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


class PageDefilante(ttk.Frame):
    """Page avec barre de défilement : placer le contenu dans `corps`."""

    def __init__(self, parent):
        super().__init__(parent)
        self.toile = tk.Canvas(self, highlightthickness=0)
        self.toile.role = "fond"
        barre = ttk.Scrollbar(self, orient="vertical", command=self.toile.yview)
        self.corps = ttk.Frame(self.toile, padding=12)
        fenetre = self.toile.create_window((0, 0), window=self.corps, anchor="nw")
        self.corps.bind("<Configure>", lambda e: self.toile.configure(scrollregion=self.toile.bbox("all")))
        self.toile.bind("<Configure>", lambda e: self.toile.itemconfigure(
            fenetre, width=max(e.width, self.corps.winfo_reqwidth())))
        self.toile.configure(yscrollcommand=barre.set)
        barre.pack(side="right", fill="y")
        self.toile.pack(side="left", fill="both", expand=True)

    def defiler(self, crans: int) -> None:
        if self.corps.winfo_height() > self.toile.winfo_height():  # tout est déjà visible : rien à faire
            self.toile.yview_scroll(crans, "units")


def repartir(largeur: int, minis: dict, poids: dict) -> dict:
    """Largeur de chaque colonne : son minimum, plus sa part de la place restante."""
    reste, total = max(0, largeur - sum(minis.values())), sum(poids[c] for c in minis) or 1
    return {c: m + int(reste * poids[c] / total) for c, m in minis.items()}


def ordonner(ids: list, valeurs: dict, inverse: bool, en_bas=()) -> list:
    """Ordre d'affichage : lignes triées, cases vides à la fin, puis les lignes `en_bas` (offres masquées)."""
    def trier(liste):
        pleines = [i for i in liste if valeurs.get(i) not in (None, "")]
        vides = [i for i in liste if valeurs.get(i) in (None, "")]
        return sorted(pleines, key=lambda i: valeurs[i], reverse=inverse) + vides
    en_bas = set(en_bas)
    return trier([i for i in ids if i not in en_bas]) + trier([i for i in ids if i in en_bas])
