"""Apparence : mode clair ou sombre, et tailles adaptées à l'agrandissement de Windows (125 %, 150 %…).

Les éléments ttk suivent leur style ; les Text, Canvas et Toplevel de tk n'en ont pas : `peindre` les colore.
Un widget tk choisit sa couleur avec l'attribut `role` (« champ » par défaut, « lecture » ou « bandeau »).
"""
import sys
import tkinter as tk
from tkinter import ttk

CLAIR = {"fond": "", "texte": "#000000", "discret": "#555555", "lien": "#0563C1", "alerte": "#9C5700",
         "champ": "#FFFFFF", "lecture": "#FAFAFA", "bandeau": "#F0F0F0", "selection": "#0078D7",
         "relance": "#FFF2CC", "masquee": "#EFEFEF", "pale": "#999999", "estompe": 235}
SOMBRE = {"fond": "#25272B", "texte": "#E6E6E6", "discret": "#A8ADB5", "lien": "#7DB7FF", "alerte": "#F0B862",
          "champ": "#1B1D20", "lecture": "#1F2125", "bandeau": "#2C2F34", "selection": "#2F5F9E",
          "relance": "#5A4A17", "masquee": "#2C2E32", "pale": "#8A8F97", "estompe": 60}


def nettete_windows() -> None:
    """À appeler avant toute fenêtre : sans cela, Windows agrandit une image de la fenêtre et le texte est flou."""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):  # Windows ancien, ou réglage déjà fait
        pass


def echelle(w: tk.Misc) -> float:
    """1 à 100 %, 1,5 à 150 %… Les polices suivent seules, les tailles en pixels doivent être multipliées."""
    return max(1.0, w.winfo_fpixels("1i") / 96)


def couleurs_du(sombre: bool) -> dict:
    return SOMBRE if sombre else CLAIR


def appliquer(fenetre: tk.Tk, sombre: bool) -> dict:
    """Règle les styles ttk puis recolore les fenêtres ouvertes. Renvoie les couleurs utilisées."""
    style, k = ttk.Style(fenetre), echelle(fenetre)
    if sombre:  # thème à part : revenir au mode clair ne garde aucune couleur sombre
        if "sombre" not in style.theme_names():
            style.theme_create("sombre", parent="clam")
        style.theme_use("sombre")
    elif "vista" in style.theme_names():
        style.theme_use("vista")
    elif "clam" in style.theme_names():
        style.theme_use("clam")
    c = dict(couleurs_du(sombre))
    if sombre:
        _style_sombre(style, c, k)
    else:
        c["fond"] = style.lookup("TFrame", "background") or "#F0F0F0"
        c["bandeau"] = c["fond"]
    style.configure("Treeview", rowheight=round(24 * k))
    style.layout("Score.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.image", {"side": "left", "sticky": ""})]})])  # sans la place réservée à la flèche « déplier »
    style.configure("Gros.TButton", font=("Segoe UI", 11, "bold"), padding=round(8 * k))
    style.configure("Discret.TLabel", foreground=c["discret"])
    style.configure("Lien.TLabel", foreground=c["lien"])
    style.configure("Alerte.TLabel", foreground=c["alerte"])
    peindre(fenetre, c)
    return c


def _style_sombre(style: ttk.Style, c: dict, k: float) -> None:
    bouton, survol, bord = "#363A40", "#434850", "#4A4F57"
    style.configure(".", background=c["fond"], foreground=c["texte"], fieldbackground=c["champ"], bordercolor=bord,
                    lightcolor=c["fond"], darkcolor=c["fond"], troughcolor=c["champ"], insertcolor=c["texte"],
                    selectbackground=c["selection"], selectforeground="#FFFFFF", arrowcolor=c["texte"])
    style.map(".", foreground=[("disabled", "#767B83")], background=[("disabled", c["fond"])])
    for nom in ("TButton", "TMenubutton"):
        style.configure(nom, background=bouton, lightcolor=bouton, darkcolor=bouton, anchor="center",
                        padding=round(5 * k), width=-11, relief="raised")
        style.map(nom, background=[("disabled", c["fond"]), ("active", survol)])
    for nom in ("TEntry", "TSpinbox", "TCombobox"):
        style.configure(nom, background=bouton)
        style.map(nom, fieldbackground=[("disabled", c["fond"]), ("readonly", c["champ"])],
                  background=[("active", survol)], arrowcolor=[("disabled", "#767B83")],
                  selectbackground=[("!focus", c["champ"])], selectforeground=[("!focus", c["texte"])])
    style.configure("TCheckbutton", indicatorbackground=c["champ"], indicatorforeground=c["texte"],
                    indicatormargin=(round(k), round(k), round(4 * k), round(k)), padding=round(2 * k))
    style.map("TCheckbutton", background=[("active", c["fond"])],
              indicatorbackground=[("selected", c["selection"]), ("!selected", c["champ"])])
    style.configure("TNotebook.Tab", background=c["champ"], lightcolor=c["champ"],
                    padding=(round(6 * k), round(3 * k)))
    style.map("TNotebook.Tab", background=[("selected", bouton), ("active", survol)],
              lightcolor=[("selected", bouton)])
    style.configure("Treeview", background=c["champ"])
    style.map("Treeview", background=[("selected", c["selection"])], foreground=[("selected", "#FFFFFF")])
    style.configure("Treeview.Heading", font="TkHeadingFont", relief="raised", padding=round(3 * k), background=bouton, lightcolor=bouton, darkcolor=bouton)
    style.map("Treeview.Heading", background=[("active", survol)])
    for nom in ("TScrollbar", "Vertical.TScrollbar", "Horizontal.TScrollbar", "TScale", "Horizontal.TScale"):
        style.configure(nom, background=bouton)
        style.map(nom, background=[("disabled", c["fond"]), ("active", survol)])
    style.configure("TProgressbar", background=c["selection"])


def peindre(w: tk.Misc, c: dict) -> None:
    """Colore `w` et tout ce qu'il contient."""
    if isinstance(w, (tk.Tk, tk.Toplevel)):
        w.configure(background=c["fond"])
        _barre_titre(w, c["fond"] == SOMBRE["fond"])
    elif hasattr(w, "colorer"):  # dessine lui-même ses couleurs
        w.colorer(c)
    elif isinstance(w, tk.Text):
        w.configure(background=c[getattr(w, "role", "champ")], foreground=c["texte"], insertbackground=c["texte"],
                    highlightbackground=c["pale"] if c["fond"] == SOMBRE["fond"] else c["fond"])
    elif isinstance(w, tk.Menu):
        w.configure(background=c["bandeau"], foreground=c["texte"], activebackground=c["selection"],
                    activeforeground="#FFFFFF", selectcolor=c["texte"], disabledforeground=c["pale"])
    elif isinstance(w, tk.Canvas) and getattr(w, "role", ""):
        w.configure(background=c[w.role])
    elif isinstance(w, ttk.Combobox):
        liste = w.tk.call("ttk::combobox::PopdownWindow", w)  # liste déroulante, inconnue de tkinter
        w.tk.call(f"{liste}.f.l", "configure", "-background", c["champ"], "-foreground", c["texte"],
                  "-selectbackground", c["selection"], "-selectforeground", "#FFFFFF")
        return
    for enfant in list(w.children.values()):
        peindre(enfant, c)


def _barre_titre(w, sombre: bool) -> None:
    """Barre de titre sombre (Windows 10 récent et Windows 11) ; sans effet ailleurs."""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        w.update_idletasks()
        valeur = ctypes.c_int(int(sombre))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(ctypes.windll.user32.GetParent(w.winfo_id())), 20, ctypes.byref(valeur), 4)
    except (AttributeError, OSError):
        pass
