"""Fenêtre principale du programme."""
import os
import queue
import re
import threading
import tkinter as tk
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from PIL import ImageTk
from tkinter import ttk, filedialog, messagebox, simpledialog

from . import config, candidature, excel, recherche, verification, cv, automatique, pertinence, redaction_ia, geo, liens, \
    couleurs, itineraire, theme, __version__
from .carte import Carte
from .models import Offre
from .sources import linkedin, francetravail, francetravail_site, adzuna, bot, choisir_service_public, entreprises, meteojob
from .stockage import Stockage, STATUTS
from .widgets import FiltreScore, InfoBulle, PageDefilante, ordonner, repartir

# ces sources ne donnent que la commune : le trajet s'arrête à son centre
COMMUNE_SEULE = (francetravail_site.SOURCE, choisir_service_public.SOURCE, meteojob.SOURCE, *entreprises.SITES, "Manuel",
                 "LinkedIn")
DECROISSANT_D_ABORD = ("score", "salaire", "publiee", "candidature", "relance")  # premier clic : le meilleur ou le plus récent

# liste des offres : {colonne: (nom, largeur minimale, part de la place restante)}
COLONNES = {"titre": ("Titre", 130, 5), "entreprise": ("Entreprise", 80, 3), "lieu": ("Lieu", 70, 2),
            "trajet": ("Trajet", 60, 0), "salaire": ("Salaire / mois", 92, 1), "publiee": ("Publiée le", 78, 0),
            "source": ("Source", 74, 1), "statut": ("Statut", 60, 0)}
RACCOURCIS = [("F5", "lancer la recherche"), ("Ctrl + F", "filtrer la liste"), ("Entrée", "ouvrir l'offre sur son site"),
              ("F", "ajouter aux favoris ou retirer"), ("Suppr", "masquer l'offre"), ("Ctrl + Z", "annuler le masquage"),
              ("Clic droit", "toutes les actions sur une offre ; sur les titres de colonnes : choisir les colonnes")]

LIENS_AIDE = {
    "Adzuna (gratuit, pour les particuliers)": "https://developer.adzuna.com/signup",
    "France Travail (organismes seulement)": "https://francetravail.io/data/api/offres-emploi",
    "Navitia": "https://navitia.io/inscription",
    "Mot de passe d'application Gmail": "https://myaccount.google.com/apppasswords",
    "Clé Anthropic (lettre par l'IA, payant)": "https://console.anthropic.com/settings/keys",
}


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Recherche Emploi {__version__}")
        self.k = theme.echelle(self)
        large, haut = self.winfo_screenwidth(), self.winfo_screenheight() - self._px(80)  # barre des tâches, titre
        self.geometry(f"{min(self._px(1600), large)}x{min(self._px(860), haut)}")
        self.minsize(min(self._px(1100), large), min(self._px(600), haut))
        if os.name == "nt" and self._px(1600) >= large:  # petit écran : toute la place disponible
            self.state("zoomed")
        premier_lancement = not config.SETTINGS_FILE.exists()
        self.reglages = config.load()
        self.base = Stockage()
        self.q = queue.Queue()
        self._stop = False
        self._occupe = False

        self._annulations = []  # masquages à annuler : [{clé: ancienne valeur}]
        self.couleurs = theme.appliquer(self, bool(self.reglages["mode_sombre"]))

        self.statut = tk.StringVar(value="Prêt.")
        bas = ttk.Frame(self)  # placée en premier : elle reste visible même dans une petite fenêtre
        bas.pack(side="bottom", fill="x", padx=6, pady=(0, 6))
        ttk.Label(bas, textvariable=self.statut).pack(side="left")
        self.barre = ttk.Progressbar(bas, length=self._px(220), mode="determinate")
        self.barre.pack(side="right")
        self.v_sombre = tk.BooleanVar(value=bool(self.reglages["mode_sombre"]))
        self.bt_mode = ttk.Button(bas, command=lambda: (self.v_sombre.set(not self.v_sombre.get()), self._changer_mode()))
        self.bt_mode.pack(side="right", padx=8)

        self.onglets = ttk.Notebook(self)
        self.onglets.pack(fill="both", expand=True, padx=6, pady=6)
        self._onglet_principal()
        self._onglet_candidatures()
        self._onglet_linkedin()
        self._onglet_parametres()
        self._changer_mode(enregistrer=False)
        self.bind("<F5>", lambda e: self.lancer_recherche())
        self.bind("<Control-f>", self._aller_au_filtre)
        self.bind_all("<MouseWheel>", self._molette)

        self._maj_quota()
        resume = automatique.dernier_resume()
        if resume:
            self.journal.insert("end", automatique.texte_resume(resume) + "\n")
            if resume["nouvelles"]:
                self.journal.insert("end", "Les nouvelles offres du jour sont en gras dans la liste.\n")
        self.after(150, self._pomper)
        self.after(600, self._rappels)
        if premier_lancement and not self.reglages["adzuna_app_id"]:
            self.onglets.select(self.cadre_param)
            self.pages.select(1)  # Sites d'offres : là où se colle la clé
            self.after(800, lambda: self._aide_adzuna(bienvenue=True))

    # -------------------------------------------------------------- apparence
    def _px(self, n) -> int:
        """Taille en pixels adaptée à l'agrandissement de Windows."""
        return round(n * self.k)

    def _changer_mode(self, enregistrer=True):
        sombre = self.v_sombre.get()
        self.couleurs = theme.appliquer(self, sombre)
        self.bt_mode.config(text="☀ Mode clair" if sombre else "🌙 Mode sombre")
        self._pastilles.clear()
        for arbre in (self.arbre, self.arbre_c):
            self._couleurs_tableau(arbre)
        if enregistrer:
            self.reglages["mode_sombre"] = sombre
            config.save(self.reglages)
        self.rafraichir()

    def _couleurs_tableau(self, arbre):
        c = self.couleurs
        arbre.tag_configure("expiree", foreground=c["pale"])
        arbre.tag_configure("relance", background=c["relance"])
        arbre.tag_configure("nouvelle", font=("Segoe UI", 9, "bold"))
        arbre.tag_configure("ecartee", foreground=c["pale"], font=("Segoe UI", 9, "italic"))
        arbre.tag_configure("masquee", foreground=c["pale"], background=c["masquee"])

    def _fenetre(self, titre, largeur, hauteur) -> tk.Toplevel:
        w = tk.Toplevel(self)
        w.title(titre)
        w.geometry(f"{min(self._px(largeur), self.winfo_screenwidth())}x"
                   f"{min(self._px(hauteur), self.winfo_screenheight() - self._px(80))}")
        w.after_idle(lambda: w.winfo_exists() and theme.peindre(w, self.couleurs))  # une fois son contenu en place
        return w

    def _menu(self) -> tk.Menu:
        if getattr(self, "_menu_ouvert", None):
            self._menu_ouvert.destroy()
        self._menu_ouvert = tk.Menu(self, tearoff=0)
        return self._menu_ouvert

    def _montrer_menu(self, menu, e):
        theme.peindre(menu, self.couleurs)
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _molette(self, e):
        """Fait défiler la page de Paramètres sous la souris (une zone de texte défile déjà toute seule)."""
        if isinstance(e.widget, tk.Misc) and not isinstance(e.widget, tk.Text) and e.widget.winfo_toplevel() is self \
                and self.onglets.select() == str(self.cadre_param):
            self.nametowidget(self.pages.select()).defiler(int(-e.delta / 120))

    def _aller_au_filtre(self, _):
        self.onglets.select(0)
        self.entree_filtre.focus_set()
        self.entree_filtre.select_range(0, "end")

    # ------------------------------------------------------------------ outils
    def _tache(self, fonction, fin=None):
        """Lance un travail long sans figer la fenêtre."""
        if self._occupe:
            messagebox.showwarning("Patience", "Une opération est déjà en cours.")
            return
        self._occupe = True
        self._stop = False

        def corps():
            try:
                res = fonction()
                self.q.put(("fin", fin, res, None))
            except Exception as e:  # noqa: BLE001
                self.q.put(("fin", fin, None, e))

        threading.Thread(target=corps, daemon=True).start()

    def _pomper(self):
        try:
            while True:
                msg = self.q.get_nowait()
                if msg[0] == "log":
                    self.journal.insert("end", msg[1] + "\n")
                    self.journal.see("end")
                    self.statut.set(msg[1].strip())
                elif msg[0] == "prog":
                    self.barre["maximum"] = msg[2]
                    self.barre["value"] = msg[1]
                elif msg[0] == "trajet":
                    self._trajet_recu(*msg[1:])
                elif msg[0] == "fin":
                    self._occupe = False
                    self.barre["value"] = 0
                    _, fin, res, err = msg
                    if err:
                        self.statut.set(f"Erreur : {err}")
                        messagebox.showerror("Erreur", str(err))
                    elif fin:
                        fin(res)
        except queue.Empty:
            pass
        self.after(150, self._pomper)

    def log(self, texte):
        self.q.put(("log", texte))

    def _lien(self, parent, texte, url):
        l = ttk.Label(parent, text=texte, style="Lien.TLabel", cursor="hand2")
        l.bind("<Button-1>", lambda e: webbrowser.open(url))
        return l

    # ------------------------------------------------------- Écran principal
    def _onglet_principal(self):
        f = ttk.Frame(self.onglets, padding=6)
        self.onglets.add(f, text="  🔍 Recherche  ")
        panneaux = ttk.PanedWindow(f, orient="horizontal")
        panneaux.pack(fill="both", expand=True)
        gauche, milieu, droite = ttk.Frame(panneaux), ttk.Frame(panneaux), ttk.Frame(panneaux)
        panneaux.add(gauche, weight=0)
        panneaux.add(milieu, weight=1)
        panneaux.add(droite, weight=0)
        self._colonne_criteres(gauche)
        self._colonne_offres(milieu)
        self._colonne_resume(droite)

    # ---- colonne de gauche : ce que je cherche
    def _colonne_criteres(self, parent):
        crit = ttk.LabelFrame(parent, text="Ce que je cherche", padding=8)
        crit.pack(fill="x", padx=(0, 6))
        self.v_mots = tk.StringVar(value=self.reglages["mots_cles"])
        self.v_rayon = tk.IntVar(value=self.reglages["rayon_km"])
        self.v_sal_mode = tk.StringVar(value=self.reglages["salaire_mode"])
        self.v_sal_unite = tk.StringVar(value=self.reglages["salaire_unite"])
        self.v_sal_min = tk.IntVar(value=int(self.reglages["salaire_min"]))
        self.v_sal_max = tk.IntVar(value=int(self.reglages["salaire_max"]))
        self.v_trajet = tk.IntVar(value=self.reglages["trajet_max_min"])
        self.v_transport = tk.StringVar(value=self.reglages["transport"])
        self.v_contrats = {c: tk.BooleanVar(value=c in self.reglages["contrats"]) for c in config.CONTRATS}
        self.v_inconnu = tk.BooleanVar(value=self.reglages["garder_salaire_inconnu"])

        ttk.Label(crit, text="Métiers / mots-clés (plusieurs : séparer par ; ) :").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Entry(crit, textvariable=self.v_mots, width=36).grid(row=1, column=0, columnspan=2, sticky="we", pady=(0, 6))
        ttk.Label(crit, text="Distance max (km) :").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(crit, from_=0, to=200, increment=5, textvariable=self.v_rayon, width=7).grid(row=2, column=1, sticky="w")
        ttk.Label(crit, text="Contrats acceptés :").grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        cf = ttk.Frame(crit)
        cf.grid(row=4, column=0, columnspan=2, sticky="w")
        for i, (c, v) in enumerate(self.v_contrats.items()):
            ttk.Checkbutton(cf, text=c, variable=v).grid(row=i // 3, column=i % 3, sticky="w", padx=(0, 10))
        crit.columnconfigure(1, weight=1)

        self.lbl_plus = ttk.Label(crit, style="Lien.TLabel", cursor="hand2")
        self.lbl_plus.grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.lbl_plus.bind("<Button-1>", lambda e: self._deplier(not self.reglages["criteres_deplies"], enregistrer=True))
        self.lbl_resume_crit = ttk.Label(crit, style="Discret.TLabel", wraplength=self._px(290), justify="left")
        self.lbl_resume_crit.grid(row=6, column=0, columnspan=2, sticky="w")
        plus = self.cadre_plus = ttk.Frame(crit)
        plus.grid(row=7, column=0, columnspan=2, sticky="we", pady=(4, 0))
        plus.columnconfigure(1, weight=1)
        self.v_exclus = tk.StringVar(value=self.reglages.get("mots_exclus", ""))
        ttk.Label(plus, text="Mots à exclure du titre (ex. : commercial; nuit) :").grid(row=0, column=0, columnspan=2,
                                                                                    sticky="w")
        ttk.Entry(plus, textvariable=self.v_exclus, width=36).grid(row=1, column=0, columnspan=2, sticky="we", pady=(0, 6))
        self.v_exclus.trace_add("write", lambda *a: self._maj_exclus())
        ttk.Label(plus, text="Trajet max (min) :").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(plus, from_=0, to=240, increment=5, textvariable=self.v_trajet, width=7).grid(row=2, column=1, sticky="w")
        ttk.Label(plus, text="Transport :").grid(row=3, column=0, sticky="w")
        ttk.Combobox(plus, textvariable=self.v_transport, values=config.TRANSPORTS, state="readonly",
                     width=22).grid(row=3, column=1, sticky="w", pady=2)

        ttk.Label(plus, text="Salaire :").grid(row=4, column=0, sticky="w", pady=(6, 0))
        ttk.Combobox(plus, textvariable=self.v_sal_mode, values=config.MODES_SALAIRE, state="readonly",
                     width=20).grid(row=4, column=1, sticky="w", pady=(6, 0))
        sf = ttk.Frame(plus)
        sf.grid(row=5, column=0, columnspan=2, sticky="w", pady=2)
        self.lbl_de = ttk.Label(sf, text="de")
        self.sp_min = ttk.Spinbox(sf, from_=0, to=200000, increment=100, textvariable=self.v_sal_min, width=7)
        self.lbl_a = ttk.Label(sf, text="à")
        self.sp_max = ttk.Spinbox(sf, from_=0, to=200000, increment=100, textvariable=self.v_sal_max, width=7)
        self.cb_unite = ttk.Combobox(sf, textvariable=self.v_sal_unite, values=config.UNITES_SALAIRE,
                                     state="readonly", width=12)
        for w in (self.lbl_de, self.sp_min, self.lbl_a, self.sp_max, self.cb_unite):
            w.pack(side="left", padx=1)
        self.lbl_smic = ttk.Label(plus, style="Discret.TLabel")
        self.lbl_smic.grid(row=6, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(plus, text="Garder les offres sans salaire indiqué", variable=self.v_inconnu).grid(
            row=7, column=0, columnspan=2, sticky="w")
        self.v_sal_mode.trace_add("write", lambda *a: self._maj_salaire())
        self.v_sal_unite.trace_add("write", lambda *a: self._maj_salaire())
        self._maj_salaire()
        for v in (self.v_exclus, self.v_trajet, self.v_transport, self.v_sal_mode, self.v_sal_unite, self.v_sal_min,
                  self.v_sal_max, self.v_inconnu):
            v.trace_add("write", lambda *a: self._maj_resume_criteres())
        self._deplier(self.reglages["criteres_deplies"])

        cvf = ttk.LabelFrame(parent, text="📎 Mon CV", padding=8)
        cvf.pack(fill="x", padx=(0, 6), pady=(6, 0))
        self.lbl_cv = ttk.Label(cvf, text="", wraplength=self._px(290), justify="left")
        self.lbl_cv.pack(anchor="w")
        bcv = ttk.Frame(cvf)
        bcv.pack(anchor="w", pady=(4, 0))
        ttk.Button(bcv, text="Joindre mon CV…", command=self._joindre_cv).pack(side="left")
        ttk.Button(bcv, text="✕ Retirer", command=lambda: self._joindre_cv("")).pack(side="left", padx=4)
        self._maj_lbl_cv()

        b = ttk.Frame(parent)
        b.pack(fill="x", padx=(0, 6), pady=8)
        ttk.Button(b, text="Lancer la recherche", style="Gros.TButton", command=self.lancer_recherche).pack(side="left")
        ttk.Button(b, text="Arrêter", command=lambda: setattr(self, "_stop", True)).pack(side="left", padx=6)
        self.lbl_quota = ttk.Label(parent, style="Discret.TLabel")
        self.lbl_quota.pack(anchor="w", padx=(0, 6), pady=(0, 6))

        sites = ttk.LabelFrame(parent, text="Chercher aussi sur (sans compte)", padding=8)
        sites.pack(fill="x", padx=(0, 6))
        for i, nom in enumerate(liens.SITES):
            ttk.Button(sites, text=nom, command=lambda n=nom: self._ouvrir_site(n)).grid(
                row=i // 2, column=i % 2, sticky="we", padx=2, pady=2)
        sites.columnconfigure((0, 1), weight=1)
        self.v_ouvrir_sites = tk.BooleanVar(value=bool(self.reglages.get("ouvrir_sites")))
        ttk.Checkbutton(sites, text="Les ouvrir aussi à chaque recherche", variable=self.v_ouvrir_sites).grid(
            row=len(liens.SITES), column=0, columnspan=2, sticky="w", padx=2)

        self.journal = tk.Text(parent, height=6, width=34, wrap="word", font=("Consolas", 9))
        self.journal.pack(fill="both", expand=True, padx=(0, 6), pady=(8, 0))
        self.journal.insert("end", "Les offres trouvées apparaissent dans la liste du milieu.\n")

    def _deplier(self, ouvert, enregistrer=False):
        self.reglages["criteres_deplies"] = ouvert
        self.lbl_plus.config(text="▾ Moins de critères" if ouvert else "▸ Plus de critères")
        if ouvert:
            self.cadre_plus.grid()
            self.lbl_resume_crit.grid_remove()
        else:
            self.cadre_plus.grid_remove()
            self.lbl_resume_crit.grid()
        self._maj_resume_criteres()
        if enregistrer:
            config.save(self.reglages)

    def _maj_resume_criteres(self):
        try:
            self.lbl_resume_crit.config(text=config.resume_criteres({
                "trajet_max_min": self.v_trajet.get(), "transport": self.v_transport.get(),
                "salaire_mode": self.v_sal_mode.get(), "salaire_unite": self.v_sal_unite.get(),
                "salaire_min": self.v_sal_min.get(), "salaire_max": self.v_sal_max.get(),
                "garder_salaire_inconnu": self.v_inconnu.get(), "mots_exclus": self.v_exclus.get()}))
        except (tk.TclError, ValueError):  # nombre en cours de saisie
            self.lbl_resume_crit.config(text="")

    def _maj_salaire(self):
        mode = self.v_sal_mode.get()
        smic = float(self.reglages.get("smic_mensuel_brut") or config.SMIC_MENSUEL_BRUT)
        actif = {"Minimum": ("normal", "disabled"), "Tranche (min - max)": ("normal", "normal")}.get(mode)
        self.lbl_de.config(text="à partir de" if mode == "Minimum" else "de")
        for w in (self.sp_min, self.sp_max, self.cb_unite):
            w.config(state="disabled")
        if actif:
            self.sp_min.config(state=actif[0])
            self.sp_max.config(state=actif[1])
            self.cb_unite.config(state="readonly")
        mensuel = self.v_sal_unite.get().endswith("mois")
        ref = smic if mensuel else smic * 12
        txt = f"(SMIC = {ref:,.0f} € brut {'/ mois' if mensuel else '/ an'})".replace(",", " ")
        if mode == "Au moins le SMIC":
            txt = f"≥ {smic:,.0f} € brut / mois".replace(",", " ")
        self.lbl_smic.config(text=txt)

    def _maj_exclus(self):
        self.reglages["mots_exclus"] = self.v_exclus.get()  # effet immédiat sur la liste, enregistré à la recherche
        if hasattr(self, "arbre"):
            self.rafraichir()

    def _maj_lbl_cv(self):
        p = self.reglages.get("cv_path")
        self.lbl_cv.config(text=f"📄 {Path(p).name}" if p and Path(p).exists()
                           else "Aucun CV joint : le score se basera sur les mots-clés seuls.")

    def _joindre_cv(self, chemin=None):
        if chemin is None:
            chemin = filedialog.askopenfilename(title="Mon CV", filetypes=[("CV", "*.pdf *.docx *.txt")])
            if not chemin:
                return
        self.reglages["cv_path"] = chemin
        config.save(self.reglages)
        if "cv_path" in getattr(self, "v_p", {}):
            self.v_p["cv_path"].set(chemin)
        self._maj_lbl_cv()
        self.statut.set(f"CV joint : {Path(chemin).name}" if chemin else "CV retiré.")

    def _ouvrir_site(self, *noms):
        termes = [t.strip() for t in self.v_mots.get().split(";") if t.strip()]
        if not termes:
            messagebox.showinfo("Recherche", "Indiquez d'abord un métier ou un mot-clé.")
            return
        adresse = self.reglages.get("adresse", "")
        try:
            rayon = int(self.v_rayon.get())
        except (tk.TclError, ValueError):
            rayon = 0

        def ouvrir():  # dans un thread : le géocodage passe par Internet (aucun widget touché ici)
            try:
                lieu = geo.geocoder(adresse) or {}
            except Exception:  # noqa: BLE001 - sans Internet on ouvre quand même, sans lieu précis
                lieu = {}
            ville = lieu.get("ville") or adresse
            adresses = liens.liens_recherche(termes[0], ville, rayon, lieu.get("insee", ""))
            for nom in noms:
                webbrowser.open(adresses[nom])

        threading.Thread(target=ouvrir, daemon=True).start()
        if len(termes) > 1:
            self.statut.set(f"{', '.join(noms)} : recherche « {termes[0]} » (le premier mot-clé de la liste).")

    def _lire_criteres(self):
        r = self.reglages
        try:
            r.update(mots_cles=self.v_mots.get(), rayon_km=int(self.v_rayon.get()),
                     salaire_mode=self.v_sal_mode.get(), salaire_unite=self.v_sal_unite.get(),
                     salaire_min=int(self.v_sal_min.get()), salaire_max=int(self.v_sal_max.get()),
                     trajet_max_min=int(self.v_trajet.get()),
                     transport=self.v_transport.get(), garder_salaire_inconnu=self.v_inconnu.get(),
                     mots_exclus=self.v_exclus.get(), ouvrir_sites=self.v_ouvrir_sites.get(),
                     contrats=[c for c, v in self.v_contrats.items() if v.get()])
        except (tk.TclError, ValueError):
            self._deplier(True)  # la valeur à corriger est peut-être dans la partie repliée
            messagebox.showerror("Valeur incorrecte", "La distance, le salaire et le trajet doivent être des nombres.")
            return False
        if r["salaire_mode"].startswith("Tranche") and r["salaire_max"] and r["salaire_max"] < r["salaire_min"]:
            self._deplier(True)
            messagebox.showerror("Tranche de salaire", "Le salaire maximum doit être supérieur au minimum.")
            return False
        config.save(r)
        return True

    def lancer_recherche(self):
        if not self.v_mots.get().strip() and not self._proposer_termes():
            return
        if not self._lire_criteres():
            return
        if self._occupe:
            messagebox.showwarning("Patience", "Une opération est déjà en cours.")
            return
        self.journal.delete("1.0", "end")
        reg = dict(self.reglages)
        if reg["ouvrir_sites"]:
            self._ouvrir_site(*(n for n in liens.SITES if n != "France Travail" or not (reg["ft_site"] or reg["ft_client_id"])))

        def travail():
            offres = recherche.lancer(reg, journal=self.log, stop=lambda: self._stop, avis_ia=self.base.avis_ia())
            nouvelles = self.base.enregistrer(offres)
            self._recalculer_anciennes(reg, {o.cle for o in offres})
            return offres, nouvelles

        def fin(res):
            offres, nouvelles = res
            self.log(f"✔ Terminé : {len(offres)} offres retenues, dont {nouvelles} nouvelles.")
            self.rafraichir()
            self._maj_quota()

        self._tache(travail, fin)

    def _proposer_termes(self) -> bool:
        """Mots-clés vides : propose les métiers du CV, modifiables. Faux si l'utilisateur annule."""
        texte = recherche.lire_cv(self.reglages, lambda m: None)
        termes = pertinence.termes_proposes(texte)
        if not termes:
            messagebox.showinfo("Recherche", "Indiquez au moins un métier ou un mot-clé"
                                + (" : votre CV ne permet pas d'en proposer." if texte else ", ou joignez votre CV."))
            return False
        choix = simpledialog.askstring(
            "Termes de recherche", "D'après votre CV, voici les métiers à chercher.\n"
            "Modifiez-les si besoin (plusieurs : séparer par ; ) :", initialvalue=termes, parent=self)
        if not choix or not choix.strip():
            return False
        self.v_mots.set(choix.strip())
        return True

    def _recalculer_anciennes(self, reg, sauf=()):
        """Recalcule le score des offres déjà enregistrées (sans Internet), pour que le seuil s'applique à toutes."""
        lignes = [d for d in self.base.lister(avec_masquees=True) if d["cle"] not in sauf]
        recherche.recalculer(reg, [d["offre"] for d in lignes])
        for d in lignes:
            self.base.maj_offre(d["offre"])

    # ---- colonne du milieu : les offres
    def _colonne_offres(self, parent):
        cadre = ttk.LabelFrame(parent, text="Offres", padding=6)
        cadre.pack(fill="both", expand=True, padx=6)
        haut = ttk.Frame(cadre)
        haut.pack(fill="x")
        ttk.Label(haut, text="Filtrer :").pack(side="left")
        self.v_filtre = tk.StringVar()
        self.v_filtre.trace_add("write", lambda *a: self.rafraichir())
        self.entree_filtre = ttk.Entry(haut, textvariable=self.v_filtre, width=22)
        self.entree_filtre.pack(side="left", padx=4, fill="x", expand=True)
        self.entree_filtre.bind("<Escape>", lambda e: self.v_filtre.set(""))
        ttk.Button(haut, text="Colonnes…", command=self._menu_colonnes).pack(side="left")
        haut = ttk.Frame(cadre)
        haut.pack(fill="x", pady=(4, 0))
        self.v_favoris = tk.BooleanVar(value=False)
        ttk.Checkbutton(haut, text="★ Favoris", variable=self.v_favoris, command=self.rafraichir).pack(side="left")
        self.v_cacher_exp = tk.BooleanVar(value=True)
        ttk.Checkbutton(haut, text="Cacher les expirées", variable=self.v_cacher_exp,
                        command=self.rafraichir).pack(side="left", padx=6)
        self.v_nouvelles = tk.BooleanVar(value=False)
        ttk.Checkbutton(haut, text="Sans candidature", variable=self.v_nouvelles,
                        command=self.rafraichir).pack(side="left")
        self.v_voir_ecartees = tk.BooleanVar(value=False)

        fs = ttk.Frame(cadre)
        fs.pack(fill="x", pady=(4, 0))
        ttk.Label(fs, text="Score :").pack(side="left")
        self._attente_score = None
        self.filtre_score = FiltreScore(fs, int(self.reglages["score_min"]), int(self.reglages["score_max"]),
                                        self._score_change, largeur=190, echelle=self.k)
        self.filtre_score.pack(side="left", padx=4)
        for texte, mini in (("Tous", 0), ("≥ 50", 50), ("≥ 70", 70)):
            ttk.Button(fs, text=texte, width=6, command=lambda m=mini: self.filtre_score.fixer(m, 100)).pack(
                side="left", padx=2)

        self._pastilles = {}
        self.arbre = self._tableau(cadre, tuple(COLONNES), [c[0] for c in COLONNES.values()],
                                   [c[1] for c in COLONNES.values()], score=True)
        self.v_colonnes = {c: tk.BooleanVar(value=c not in self.reglages["colonnes_cachees"]) for c in COLONNES}
        self._largeur_liste = 0
        self.arbre.bind("<Configure>", lambda e: self._ajuster_colonnes(e.width))
        self._choisir_colonnes(enregistrer=False)
        for touche, action in (("<Return>", self.ouvrir), ("<Delete>", self._masquer_au_clavier), ("<f>", self.favori),
                               ("<F>", self.favori), ("<Control-z>", self.annuler_masquage)):
            self.arbre.bind(touche, lambda e, a=action: (a(), "break")[1])
        self.arbre.bind("<Button-3>", self._clic_droit_offres)
        self.arbre.bind("<Double-1>", lambda e: self.details())
        self.arbre.bind("<<TreeviewSelect>>", lambda e: self._maj_resume())

        dessous = ttk.Frame(cadre)
        dessous.pack(fill="x")
        self.lbl_nb = ttk.Label(dessous, text="", style="Discret.TLabel")
        self.lbl_nb.pack(side="left")
        self.lbl_ecartees = ttk.Label(dessous, text="", style="Lien.TLabel", cursor="hand2")
        self.lbl_ecartees.pack(side="left", padx=10)
        self.lbl_ecartees.bind("<Button-1>", lambda e: (self.v_voir_ecartees.set(not self.v_voir_ecartees.get()),
                                                        self.rafraichir()))
        ttk.Label(dessous, text="gras = nouvelle, ★ = favori, ~ = trajet estimé", style="Discret.TLabel").pack(side="right")
        b = ttk.Frame(cadre)
        b.pack(fill="x", pady=(4, 0))
        ttk.Button(b, text="Exporter en Excel", command=self.exporter).pack(side="right")
        ttk.Button(b, text="Vérifier si elles existent toujours", command=self.verifier).pack(side="right", padx=4)

    # ---- colonnes de la liste
    def _ajuster_colonnes(self, largeur=None):
        """Partage la largeur entre les colonnes affichées ; seulement quand elle change (sinon on garde vos réglages)."""
        largeur = largeur or self.arbre.winfo_width()
        if abs(largeur - self._largeur_liste) < 3:
            return
        self._largeur_liste = largeur
        visibles = [c for c, v in self.v_colonnes.items() if v.get()]
        minis = {c: self._px(COLONNES[c][1]) for c in visibles}
        for c, l in repartir(largeur - self._px(66) - 4, minis, {c: COLONNES[c][2] for c in visibles}).items():
            self.arbre.column(c, width=l)

    def _choisir_colonnes(self, enregistrer=True):
        self.arbre.configure(displaycolumns=[c for c, v in self.v_colonnes.items() if v.get()])
        self._largeur_liste = 0
        if self.arbre.winfo_width() > 10:
            self._ajuster_colonnes()
        if enregistrer:
            self.reglages["colonnes_cachees"] = [c for c, v in self.v_colonnes.items() if not v.get()]
            config.save(self.reglages)

    def _menu_colonnes(self, e=None):
        m = self._menu()
        for c, v in self.v_colonnes.items():
            if c != "titre":
                m.add_checkbutton(label=COLONNES[c][0], variable=v, command=self._choisir_colonnes)
        if e is None:  # bouton « Colonnes… »
            e = tk.Event()
            e.x_root, e.y_root = self.winfo_pointerxy()
        self._montrer_menu(m, e)

    # ---- clic droit
    @staticmethod
    def _ligne_cliquee(arbre, e) -> str:
        """Sélectionne la ligne sous la souris, sauf si elle fait déjà partie d'une sélection de plusieurs lignes."""
        ligne = arbre.identify_row(e.y)
        if ligne and ligne not in arbre.selection():
            arbre.selection_set(ligne)
        arbre.focus_set()
        return ligne

    def _clic_droit_offres(self, e):
        if self.arbre.identify_region(e.x, e.y) == "heading":
            self._menu_colonnes(e)
            return
        cle = self._ligne_cliquee(self.arbre, e)
        if not cle:
            return
        sel = self.arbre.selection()
        une = "normal" if len(sel) == 1 else "disabled"
        url = self._lignes[cle]["offre"].url
        m = self._menu()
        m.add_command(label="Ouvrir l'offre", accelerator="Entrée", state=une if url else "disabled", command=self.ouvrir)
        m.add_command(label="Voir les détails", state=une, command=self.details)
        m.add_command(label="✉ Postuler…", state=une, command=self.preparer)
        m.add_command(label="Copier le lien", state=une if url else "disabled", command=lambda: self._copier(url))
        m.add_separator()
        m.add_command(label="Retirer des favoris" if self._tous_favoris(sel) else "★ Ajouter aux favoris",
                      accelerator="F", command=self.favori)
        m.add_command(label="📌 Suivre : à postuler", command=self._a_postuler,
                      state="disabled" if all(self._lignes[c]["statut"] for c in sel) else "normal")
        m.add_command(label="Réafficher" if self._toutes_masquees(sel) else "Masquer", accelerator="Suppr",
                      command=self.masquer)
        m.add_command(label="Annuler le dernier masquage", accelerator="Ctrl+Z", command=self.annuler_masquage,
                      state="normal" if self._annulations else "disabled")
        m.add_separator()
        m.add_command(label="Vérifier si elle existe toujours" if len(sel) == 1 else "Vérifier si elles existent toujours",
                      command=self.verifier)
        self._montrer_menu(m, e)

    def _copier(self, texte):
        self.clipboard_clear()
        self.clipboard_append(texte)
        self.statut.set("Lien copié.")

    def _a_postuler(self):
        """Met les offres choisies dans le suivi, sans toucher à celles qui y sont déjà."""
        sel = [c for c in self.arbre.selection() if not self._lignes[c]["statut"]]
        for cle in sel:
            self.base.maj(cle, statut="À postuler")
        self.rafraichir()
        self.statut.set(f"{len(sel)} offre(s) ajoutée(s) au suivi : à postuler.")

    def _score_change(self, mini, maxi):
        self.reglages["score_min"], self.reglages["score_max"] = mini, maxi
        if self._attente_score:
            self.after_cancel(self._attente_score)

        def appliquer():  # une seule fois, quand la poignée ralentit
            self._attente_score = None
            config.save(self.reglages)
            self.rafraichir()
        self._attente_score = self.after(120, appliquer)

    def _pastille(self, score, pale):
        cle = (int(score), pale)
        if cle not in self._pastilles:  # gardées ici, sinon Tk les efface
            self._pastilles[cle] = ImageTk.PhotoImage(couleurs.pastille(
                *cle, self._px(40), self._px(18), self.couleurs["estompe"]), master=self)
        return self._pastilles[cle]

    # ---- colonne de droite : résumé de l'offre sélectionnée
    def _colonne_resume(self, parent):
        cadre = ttk.LabelFrame(parent, text="Résumé de l'offre", padding=6)
        cadre.pack(fill="both", expand=True, padx=(6, 0))
        b = ttk.Frame(cadre)
        b.pack(side="bottom", fill="x", pady=(6, 0))
        self.bt_postuler = ttk.Button(b, text="✉ Postuler…", style="Gros.TButton",
                                      command=lambda: self.preparer(self._cle_resume))
        self.bt_postuler.pack(side="right")
        self.bt_ouvrir = ttk.Button(b, text="Ouvrir l'offre", command=lambda: self.ouvrir(self._cle_resume))
        self.bt_ouvrir.pack(side="left")
        self.bt_masquer = ttk.Button(b, text="Masquer", command=self.masquer)
        self.bt_masquer.pack(side="left", padx=4)
        self.bt_favori = ttk.Button(b, text="☆", width=3, command=self.favori)
        self.bt_favori.pack(side="left", padx=(0, 4))
        self.bulle_favori = InfoBulle(self.bt_favori)
        self.bt_favori.bind("<Enter>", lambda e: self.bulle_favori.montrer(
            "Ajouter aux favoris ou retirer (touche F)", e.x_root, e.y_root))
        self.bt_favori.bind("<Leave>", lambda e: self.bulle_favori.cacher())
        self.carte = Carte(cadre, echelle=self.k)
        self.carte.pack(fill="x")
        self.etapes = tk.Text(cadre, height=1, width=40, wrap="word", font=("Segoe UI", 9), relief="flat",
                              cursor="arrow", padx=2, pady=3, spacing1=1, spacing3=1, highlightthickness=0)
        self.etapes.role = "bandeau"
        self.etapes.pack(fill="x")
        self.bulle_etapes = InfoBulle(self)
        self.bt_google = ttk.Button(cadre, text="Itinéraire dans Google Maps", command=self._ouvrir_google)
        self.bt_google.pack(anchor="w", pady=(2, 4))
        self._trajet_vu = None       # (offre, transport, adresse) affichés sur la carte
        self._trajet_numero = 0      # une réponse arrivée après un changement d'offre est ignorée
        self._trajet_attente = None
        self._trajet_etat = {}
        self.v_transport.trace_add("write", lambda *a: self._maj_resume())
        zone = ttk.Frame(cadre)
        zone.pack(fill="both", expand=True)
        self.resume = tk.Text(zone, width=40, height=5, wrap="word", font=("Segoe UI", 10), padx=8, pady=8,
                              relief="flat", cursor="arrow", highlightthickness=0)
        self.resume.role = "lecture"
        sb = ttk.Scrollbar(zone, orient="vertical", command=self.resume.yview)
        self.resume.configure(yscrollcommand=sb.set)
        self.resume.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self._cle_resume = None

    def _maj_resume(self):
        sel = self.arbre.selection()
        d = self._lignes.get(sel[0]) if len(sel) == 1 else None
        self._cle_resume = d["cle"] if d else None
        t = self.resume
        t.config(state="normal")
        t.delete("1.0", "end")
        if d:
            _remplir_resume(t, dict(d, ecartee=self._raison(d)), self._itineraire(d))
        else:
            t.insert("end", f"{len(sel)} offres sélectionnées." if sel else
                     "Sélectionnez une offre dans la liste pour voir son résumé ici.")
        t.config(state="disabled")
        etat = "normal" if d else "disabled"
        for w in (self.bt_postuler, self.bt_ouvrir):
            w.config(state=etat)
        self.bt_masquer.config(state="normal" if sel else "disabled",
                               text="Réafficher" if self._toutes_masquees(sel) else "Masquer")
        self.bt_favori.config(state="normal" if sel else "disabled", text="★" if self._tous_favoris(sel) else "☆")
        self._demander_trajet(d)

    def _raison(self, d) -> str:
        """Pourquoi l'offre est écartée ; jamais pour un favori, une candidature ou une offre masquée à la main."""
        if d["statut"] or d["masquee"] or d["favori"]:
            return ""
        return pertinence.ecartee(d["offre"], self.reglages.get("seuil_pertinence", 40),
                                  self.reglages.get("mots_exclus", ""))

    # ---- carte et itinéraire
    def _itineraire(self, d) -> dict | None:
        """Itinéraire déjà reçu pour cette offre, s'il est celui affiché sur la carte."""
        if self._trajet_vu and self._trajet_vu[0] == d["cle"] and self._trajet_vu[1] == self.v_transport.get():
            return self._trajet_etat.get("itineraire")
        return None

    def _demander_trajet(self, d):
        """Calcule le trajet de l'offre choisie, dans son propre thread : possible même pendant une recherche."""
        adresse, transport = self.reglages.get("adresse", "").strip(), self.v_transport.get()
        voulu = (d["cle"], transport, adresse) if d else None
        if voulu == self._trajet_vu and (d or self._trajet_numero):
            return
        self._trajet_vu, self._trajet_etat = voulu, {}
        self._trajet_numero += 1
        if self._trajet_attente:
            self.after_cancel(self._trajet_attente)
            self._trajet_attente = None
        self.bt_google.config(state="normal" if d and (d["offre"].lat is not None or d["offre"].lieu) else "disabled")
        self._montrer_etapes(None)
        if not d:
            self.carte.message("Choisissez une offre pour voir le trajet.")
            return
        o = d["offre"]
        self.carte.message("Recherche du trajet…")
        numero, lat, lon, lieu = self._trajet_numero, o.lat, o.lon, o.lieu

        def travail():
            res = {}
            try:
                arrivee = (lat, lon) if lat is not None else _position(lieu)
                res["arrivee"] = arrivee
                if not arrivee:
                    raise itineraire.ErreurItineraire("Lieu de l'offre inconnu : pas de trajet possible.")
                if not adresse:
                    raise itineraire.ErreurItineraire("Indiquez votre adresse de départ dans Paramètres pour voir le trajet.")
                depart = geo.geocoder(adresse)
                if not depart:
                    raise itineraire.ErreurItineraire("Adresse de départ introuvable : vérifiez-la dans Paramètres.")
                res["depart"] = (depart["lat"], depart["lon"])
                res["itineraire"] = itineraire.calculer(transport, *res["depart"], *arrivee)
            except itineraire.ErreurItineraire as e:
                res["erreur"] = str(e)
            except Exception:  # noqa: BLE001 - pas d'Internet, le plus souvent
                res["erreur"] = "Trajet indisponible : vérifiez votre connexion Internet."
            self.q.put(("trajet", numero, d["cle"], transport, res))

        def partir():
            self._trajet_attente = None
            threading.Thread(target=travail, daemon=True).start()
        self._trajet_attente = self.after(500, partir)  # on ne demande rien si l'utilisateur ne fait que passer

    def _trajet_recu(self, numero, cle, transport, res):
        it = res.get("itineraire")
        ligne = self._lignes.get(cle)
        if it and ligne and transport == self.reglages.get("transport"):  # la vraie durée remplace l'estimation
            o = ligne["offre"]
            if (o.trajet_min, o.trajet_estime) != (it["minutes"], False) or o.lat is None:
                o.trajet_min, o.trajet_estime = it["minutes"], False
                o.lat, o.lon = res["arrivee"]
                self.base.maj_offre(o)
                if self.arbre.exists(cle):
                    self.arbre.set(cle, "trajet", str(it["minutes"]))
                    self.arbre.valeurs[cle]["trajet"] = it["minutes"]
        if numero != self._trajet_numero:
            return
        self._trajet_etat = res
        if res.get("arrivee"):
            self.carte.montrer(res.get("depart"), res["arrivee"], it["etapes"] if it else ())
        else:
            self.carte.message(res["erreur"])
        self._montrer_etapes(it, res.get("erreur", ""))
        if it:
            self._maj_resume()

    def _montrer_etapes(self, it, erreur=""):
        """Étapes du trajet en pastilles : « 42 min  À pied 4 min › Bus 615 › RER B »."""
        t = self.etapes
        self.bulle_etapes.cacher()
        t.config(state="normal")
        t.delete("1.0", "end")
        if it:
            t.tag_configure("b", font=("Segoe UI", 10, "bold"))
            t.insert("end", _duree(it["minutes"]), "b")
            for i, e in enumerate(it["etapes"]):
                t.insert("end", " › " if i else "  ")
                a_pied = e["mode"] == "WALK"
                etiquette = tk.Label(t, text=e["nom"], font=("Segoe UI", 8, "normal" if a_pied else "bold"), padx=4,
                                     background="#E0E0E0" if a_pied else e["couleur"],
                                     foreground="#333333" if a_pied else couleurs.texte_sur(e["couleur"]))
                texte = itineraire.texte_etape(e)
                etiquette.bind("<Enter>", lambda ev, x=texte: self.bulle_etapes.montrer(x, ev.x_root, ev.y_root))
                etiquette.bind("<Leave>", lambda ev: self.bulle_etapes.cacher())
                t.window_create("end", window=etiquette)
        elif erreur:
            t.insert("end", erreur)
        t.config(state="disabled")
        t.update_idletasks()
        lignes = t.count("1.0", "end", "displaylines")
        t.config(height=min(4, max(1, lignes[0] if isinstance(lignes, tuple) else lignes or 1)))

    def _ouvrir_google(self):
        d = self._lignes.get(self._cle_resume)
        if not d:
            return
        o = d["offre"]
        arrivee = f"{o.lat},{o.lon}" if o.lat is not None else o.lieu
        webbrowser.open(liens.itineraire_google(self.reglages.get("adresse", ""), arrivee, self.v_transport.get()))

    def _tableau(self, parent, cols, noms, larg, score=False):
        cadre = ttk.Frame(parent)
        cadre.pack(fill="both", expand=True, pady=6)
        arbre = ttk.Treeview(cadre, columns=cols, show="tree headings" if score else "headings", selectmode="extended",
                             style="Score.Treeview" if score else "Treeview")
        arbre.noms = dict(zip(cols, noms))
        arbre.valeurs = {}    # {ligne: {colonne: valeur brute}} : on trie les nombres et les dates, pas leur texte
        arbre.en_bas = set()  # offres masquées : toujours après les autres
        arbre.tri = ("score", True) if score else ("candidature", True)
        if score:  # une case ne peut pas avoir sa propre couleur : le score est une image, dans la colonne « #0 »
            arbre.noms["score"] = "Score"
            arbre.column("#0", width=66, minwidth=60, stretch=False, anchor="center")
            arbre.column("#0", width=self._px(66))
        centrees = ("trajet", "publiee", "statut", "candidature", "relance", "en_ligne")
        for c, w in zip(cols, larg):
            arbre.column(c, width=self._px(w), stretch=not score, anchor="center" if c in centrees else "w")
        for c in arbre.noms:
            arbre.heading("#0" if c == "score" else c, command=lambda c=c, a=arbre: self._trier(a, c))
        self._maj_entetes(arbre)
        bulle = InfoBulle(arbre)

        def survol(e):
            entete = arbre.identify_region(e.x, e.y) == "heading"
            arbre.config(cursor="hand2" if entete else "")
            if entete:
                num = arbre.identify_column(e.x)
                c = "score" if num == "#0" else arbre.column(num, "id")
                bulle.montrer(f"Cliquez pour classer par « {arbre.noms[c]} ». Cliquez encore pour inverser l'ordre.",
                              e.x_root, e.y_root)
            else:
                bulle.cacher()
        arbre.bind("<Motion>", survol, add="+")
        arbre.bind("<Leave>", lambda e: bulle.cacher(), add="+")
        sb = ttk.Scrollbar(cadre, orient="vertical", command=arbre.yview)
        arbre.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        sbx = ttk.Scrollbar(cadre, orient="horizontal", command=arbre.xview)

        def largeur_vue(debut, fin):  # barre horizontale seulement si les colonnes ne tiennent pas
            sbx.set(debut, fin)
            if float(debut) <= 0 and float(fin) >= 1:
                sbx.pack_forget()
            elif not sbx.winfo_manager():
                sbx.pack(side="bottom", fill="x", before=arbre)
        arbre.configure(xscrollcommand=largeur_vue)
        arbre.pack(side="left", fill="both", expand=True)
        return arbre

    @staticmethod
    def _maj_entetes(arbre):
        """⇅ : colonne que l'on peut classer ; ▲ ou ▼ : classement en cours."""
        for c, nom in arbre.noms.items():
            fleche = ("▼" if arbre.tri[1] else "▲") if arbre.tri[0] == c else "⇅"
            arbre.heading("#0" if c == "score" else c, text=f"{nom} {fleche}")

    def _trier(self, arbre, col):
        deja, inverse = arbre.tri
        arbre.tri = (col, not inverse if deja == col else col in DECROISSANT_D_ABORD)
        self._maj_entetes(arbre)
        self._appliquer_tri(arbre)

    @staticmethod
    def _appliquer_tri(arbre):
        col, inverse = arbre.tri
        ids = list(arbre.get_children(""))
        valeurs = {i: arbre.valeurs[i].get(col) for i in ids}
        for i, iid in enumerate(ordonner(ids, valeurs, inverse, arbre.en_bas)):
            arbre.move(iid, "", i)

    def rafraichir(self):
        lignes = self.base.lister(avec_masquees=True)
        self._lignes = {d["cle"]: d for d in lignes}
        gardees = [c for c in self.arbre.selection() if c in self._lignes]
        filtre = self.v_filtre.get().lower() if hasattr(self, "v_filtre") else ""
        aujourdhui = date.today().isoformat()
        self.arbre.delete(*self.arbre.get_children())
        self.arbre.valeurs, self.arbre.en_bas = {}, set()
        n = ecartees = masquees = 0
        mini, maxi = self.reglages["score_min"], self.reglages["score_max"]
        voir = self.v_voir_ecartees.get()
        for d in sorted(lignes, key=lambda d: -d["offre"].score):
            o = d["offre"]
            if self.v_cacher_exp.get() and d["en_ligne"] == "Non":
                continue
            if self.v_nouvelles.get() and d["statut"]:
                continue
            if self.v_favoris.get() and not d["favori"]:
                continue
            if filtre and filtre not in f"{o.titre} {o.entreprise} {o.lieu} {o.source}".lower():
                continue
            if not mini <= int(o.score) <= maxi:
                continue
            raison = self._raison(d)
            if raison:
                ecartees += 1
                if not voir:
                    continue
            trajet = "" if o.trajet_min is None else (f"~{int(o.trajet_min)}" if o.trajet_estime else str(int(o.trajet_min)))
            sal = _salaire_mensuel(o) or o.salaire_texte
            tags = ("expiree",) if d["en_ligne"] == "Non" else ()
            if d["ajoutee_le"] == aujourdhui and not d["statut"]:
                tags += ("nouvelle",)
            if raison:
                tags = ("ecartee",)
            if d["masquee"]:
                tags = ("masquee",)
                masquees += 1
                self.arbre.en_bas.add(d["cle"])
            pale = bool(d["masquee"] or raison or d["en_ligne"] == "Non")
            self.arbre.valeurs[d["cle"]] = {
                "score": o.score, "titre": pertinence.normaliser(o.titre), "entreprise": pertinence.normaliser(o.entreprise),
                "lieu": pertinence.normaliser(o.lieu), "trajet": o.trajet_min, "salaire": o.salaire_min,
                "publiee": o.date_publication, "source": pertinence.normaliser(o.source),
                "statut": STATUTS.index(d["statut"]) if d["statut"] in STATUTS[1:] else None}
            self.arbre.insert("", "end", iid=d["cle"], tags=tags, image=self._pastille(o.score, pale), values=(
                ("★ " if d["favori"] else "") + o.titre, o.entreprise, o.lieu, trajet, sal,
                _fr_court(o.date_publication), o.source, d["statut"]))
            n += 1
        self._appliquer_tri(self.arbre)
        gardees = [c for c in gardees if self.arbre.exists(c)]
        if gardees:
            self.arbre.selection_set(gardees)
        self._maj_resume()
        self.lbl_nb.config(text=f"{n} offres" + (f", dont {masquees} masquée(s)" if masquees else ""))
        self.lbl_ecartees.config(text="" if not ecartees else
                                 f"{ecartees} offre(s) écartée(s) ({'cacher' if voir else 'voir'})")
        self._rafraichir_candidatures(lignes)

    def _selection(self, arbre=None, une=True):
        sel = (arbre or self.arbre).selection()
        if not sel:
            messagebox.showinfo("Sélection", "Sélectionnez d'abord une offre dans la liste.")
            return None
        return sel[0] if une else list(sel)

    def ouvrir(self, cle=None):
        cle = cle or self._selection()
        if cle and self._lignes[cle]["offre"].url:
            webbrowser.open(self._lignes[cle]["offre"].url)

    def details(self, cle=None):
        cle = cle or self._selection()
        if not cle:
            return
        d = self._lignes[cle]
        o = d["offre"]
        w = self._fenetre(o.titre, 760, 600)
        t = tk.Text(w, wrap="word", font=("Segoe UI", 10), padx=10, pady=10)
        t.role = "lecture"
        t.pack(fill="both", expand=True)
        _remplir_resume(t, d)
        t.config(state="disabled")
        b = ttk.Frame(w, padding=6)
        b.pack(fill="x")
        ttk.Button(b, text="Ouvrir l'offre", command=lambda: self.ouvrir(cle)).pack(side="left")
        ttk.Button(b, text="✉ Préparer la candidature", command=lambda: (w.destroy(), self.preparer(cle))).pack(side="left", padx=6)
        ttk.Button(b, text="Fermer", command=w.destroy).pack(side="right")

    def _toutes_masquees(self, cles) -> bool:
        return bool(cles) and all(self._lignes[c]["masquee"] for c in cles if c in self._lignes)

    def _tous_favoris(self, cles) -> bool:
        return bool(cles) and all(self._lignes[c]["favori"] for c in cles if c in self._lignes)

    def favori(self):
        sel = self._selection(une=False)
        if sel:
            valeur = 0 if self._tous_favoris(sel) else 1
            for cle in sel:
                self.base.maj(cle, favori=valeur)
            self.rafraichir()
            self.statut.set(f"{len(sel)} offre(s) " + ("ajoutée(s) aux favoris." if valeur else "retirée(s) des favoris."))

    def masquer(self):
        """Grise l'offre et la range en bas de la liste, ou la remet à sa place si elle est déjà masquée."""
        sel = self._selection(une=False)
        if not sel:
            return
        valeur = 0 if self._toutes_masquees(sel) else 1
        self._annulations.append({c: self._lignes[c]["masquee"] for c in sel})
        suivante = self._suivante(sel) if valeur else None
        for cle in sel:
            self.base.maj(cle, masquee=valeur)
        if suivante:  # on continue la lecture au lieu de suivre l'offre en bas de la liste
            self.arbre.selection_set(suivante)
            self.arbre.focus(suivante)
        self.rafraichir()
        self.statut.set(f"{len(sel)} offre(s) " + ("masquée(s) : en gris, en bas de la liste (Ctrl + Z pour annuler)."
                                                   if valeur else "réaffichée(s)."))

    def _masquer_au_clavier(self):
        """Suppr masque, mais ne réaffiche jamais : appuyer deux fois ne doit pas annuler."""
        if self.arbre.selection() and not self._toutes_masquees(self.arbre.selection()):
            self.masquer()

    def _suivante(self, sel):
        """Offre non masquée la plus proche après la sélection, sinon avant."""
        ids = list(self.arbre.get_children(""))
        apres = ids.index(sel[-1])
        for c in ids[apres + 1:] + ids[:apres][::-1]:
            if c not in sel and not self._lignes[c]["masquee"]:
                return c
        return None

    def annuler_masquage(self):
        if not self._annulations:
            self.statut.set("Rien à annuler.")
            return
        avant = self._annulations.pop()
        for cle, valeur in avant.items():
            self.base.maj(cle, masquee=valeur)
        self.rafraichir()
        presentes = [c for c in avant if self.arbre.exists(c)]
        if presentes:
            self.arbre.selection_set(presentes)
            self.arbre.focus(presentes[0])
            self.arbre.see(presentes[0])
        self.statut.set(f"Masquage annulé pour {len(avant)} offre(s).")

    def exporter(self):
        chemin = filedialog.asksaveasfilename(
            title="Exporter en Excel", defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
            initialdir=str(config.DATA_DIR), initialfile=f"offres_{date.today().isoformat()}.xlsx")
        if not chemin:
            return
        lignes = []
        for d in sorted(self.base.lister(), key=lambda d: -d["offre"].score):  # comme la liste : écartées si affichées
            raison = self._raison(d)
            if not raison or self.v_voir_ecartees.get():
                lignes.append(dict(d, ecartee=raison))
        try:
            excel.exporter(lignes, chemin)
        except PermissionError:
            messagebox.showerror("Fichier ouvert", "Impossible d'écrire le fichier : est-il ouvert dans Excel ?")
            return
        if messagebox.askyesno("Export terminé", f"{len(lignes)} offres exportées.\nOuvrir le fichier ?"):
            os.startfile(chemin) if hasattr(os, "startfile") else webbrowser.open(Path(chemin).as_uri())

    def verifier(self):
        sel = list(self.arbre.selection())
        lignes = [self._lignes[c] for c in sel] if sel else [
            d for d in self._lignes.values() if d["en_ligne"] != "Non" and not d["masquee"]]
        if not lignes:
            return
        n_web = sum(1 for d in lignes if d["offre"].source != "France Travail")
        if not messagebox.askyesno("Vérification", f"Vérifier {len(lignes)} offre(s) "
                                   f"{'sélectionnée(s)' if sel else 'affichée(s)'} ?\n\n"
                                   f"Les offres hors France Travail sont vérifiées doucement (2 à 3 s chacune), "
                                   f"soit environ {max(1, round(n_web * 2.5 / 60))} min."):
            return
        r = self.reglages
        ft = francetravail.FranceTravail(r["ft_client_id"], r["ft_client_secret"]) if r["ft_client_id"] else None

        def travail():
            return verification.verifier(lignes, ft, lambda i, n: self.q.put(("prog", i, n)), lambda: self._stop)

        def fin(res):
            aujourdhui = date.today().isoformat()
            exp = 0
            for cle, etat in res.items():
                txt = {True: "Oui", False: "Non", None: "?"}[etat]
                exp += etat is False
                self.base.maj(cle, en_ligne=txt, verifiee_le=aujourdhui)
            self.statut.set(f"Vérification terminée : {exp} offre(s) expirée(s) sur {len(res)}. "
                            "« ? » = impossible de vérifier automatiquement.")
            self.rafraichir()

        self._tache(travail, fin)

    # ------------------------------------------------------------- Candidature
    def preparer(self, cle=None):
        cle = cle or self._selection()
        if not cle:
            return
        d = self._lignes.get(cle) or self.base.get(cle)
        o: Offre = d["offre"]
        r = self.reglages
        w = self._fenetre(f"Candidature - {o.titre}", 1000, 700)
        w.transient(self)
        c = ttk.Frame(w, padding=10)
        c.pack(fill="both", expand=True)
        ttk.Label(c, text=f"{o.titre} - {o.entreprise}", font=("Segoe UI", 12, "bold")).pack(anchor="w")

        g = ttk.Frame(c)
        g.pack(fill="x", pady=6)
        v_dest = tk.StringVar(value=o.email_contact)
        v_obj = tk.StringVar(value=candidature.objet(r["objet_mail"], o))
        v_cv = tk.StringVar(value=r["cv_path"])
        v_docx = tk.BooleanVar(value=False)
        ttk.Label(g, text="Destinataire :").grid(row=0, column=0, sticky="w")
        ttk.Entry(g, textvariable=v_dest, width=60).grid(row=0, column=1, sticky="we")
        ttk.Label(g, text="Objet :").grid(row=1, column=0, sticky="w")
        ttk.Entry(g, textvariable=v_obj, width=60).grid(row=1, column=1, sticky="we")
        ttk.Label(g, text="CV joint :").grid(row=2, column=0, sticky="w")
        ttk.Entry(g, textvariable=v_cv, width=60).grid(row=2, column=1, sticky="we")
        ttk.Button(g, text="…", width=3, command=lambda: v_cv.set(
            filedialog.askopenfilename(filetypes=[("CV", "*.pdf *.docx")]) or v_cv.get())).grid(row=2, column=2)
        ttk.Checkbutton(g, text="Joindre aussi la lettre en fichier Word", variable=v_docx).grid(row=3, column=1, sticky="w")
        g.columnconfigure(1, weight=1)
        if not o.email_contact:
            ttk.Label(c, style="Alerte.TLabel", text="Pas d'adresse e-mail dans l'offre : postulez sur le site avec "
                      "« Ouvrir l'offre », ou saisissez l'adresse du recruteur si vous la connaissez.", wraplength=self._px(860)).pack(anchor="w")

        ttk.Label(c, text="Lettre de motivation / message (modifiable) :").pack(anchor="w", pady=(6, 0))
        txt = tk.Text(c, wrap="word", font=("Segoe UI", 10), height=18, undo=True)
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", candidature.lettre(r["lettre_modele"], o, r))

        def sauver_lettre():
            p = filedialog.asksaveasfilename(defaultextension=".docx", filetypes=[("Word", "*.docx")],
                                             initialdir=str(config.DATA_DIR),
                                             initialfile=_nom_fichier(f"Lettre {o.entreprise or o.titre}") + ".docx")
            if p:
                candidature.lettre_docx(txt.get("1.0", "end").strip(), p)
                self.statut.set(f"Lettre enregistrée : {p}")

        def marquer_envoyee():
            aujourdhui = date.today()
            self.base.maj(cle, statut="Envoyée", candidature_le=aujourdhui.isoformat(),
                          relance_le=(aujourdhui + timedelta(days=int(r["relance_jours"]))).isoformat())
            self.rafraichir()

        def envoyer():
            dest = v_dest.get().strip()
            if "@" not in dest:
                messagebox.showwarning("Destinataire", "Indiquez l'adresse e-mail du recruteur.", parent=w)
                return
            if not (r["smtp_email"] and r["smtp_password"]):
                messagebox.showwarning("Messagerie", "Configurez votre adresse et votre mot de passe d'application "
                                       "dans Paramètres > Envoi des e-mails.", parent=w)
                return
            corps = txt.get("1.0", "end").strip()
            pieces = [v_cv.get()] if v_cv.get() else []
            if v_docx.get():
                p = config.DATA_DIR / "lettres" / (_nom_fichier(f"Lettre {o.entreprise or o.titre}") + ".docx")
                p.parent.mkdir(parents=True, exist_ok=True)
                candidature.lettre_docx(corps, str(p))
                pieces.append(str(p))
            noms = ", ".join(Path(p).name for p in pieces) or "aucune"
            if not messagebox.askyesno("Confirmer l'envoi", f"Envoyer maintenant ce message ?\n\nDe : {r['smtp_email']}\n"
                                       f"À : {dest}\nObjet : {v_obj.get()}\nPièces jointes : {noms}\n\n"
                                       "Cette action est définitive.", icon="warning", parent=w):
                return

            def fin(_):
                marquer_envoyee()
                messagebox.showinfo("Envoyé", f"Candidature envoyée à {dest}.\nRelance prévue le "
                                    f"{(date.today() + timedelta(days=int(r['relance_jours']))).strftime('%d/%m/%Y')}.",
                                    parent=w)
                w.destroy()

            self._tache(lambda: candidature.envoyer(r, dest, v_obj.get(), corps, pieces), fin)

        def rediger_ia():
            if not r.get("anthropic_api_key"):
                messagebox.showinfo("Lettre par l'IA", "Pour faire rédiger la lettre par l'IA, ajoutez une clé Anthropic "
                                    "dans Paramètres > Lettre rédigée par l'IA.", parent=w)
                return
            self.statut.set("L'IA rédige la lettre (environ 30 secondes)…")

            def travail():
                texte_cv = ""
                try:
                    texte_cv = cv.lire_cv(v_cv.get() or r["cv_path"])
                except Exception:  # noqa: BLE001 - sans CV, l'IA s'appuie sur le profil
                    pass
                return redaction_ia.rediger(o, r, texte_cv)

            def fin(texte):
                if not w.winfo_exists():
                    return
                txt.delete("1.0", "end")
                txt.insert("1.0", texte)
                self.statut.set("Lettre rédigée par l'IA : relisez-la avant d'envoyer (Ctrl+Z pour revenir en arrière).")

            self._tache(travail, fin)

        b = ttk.Frame(c)
        b.pack(fill="x", pady=(8, 0))
        ttk.Button(b, text="✨ Rédiger avec l'IA", command=rediger_ia).pack(side="left", padx=(0, 4))
        ttk.Button(b, text="Ouvrir l'offre (postuler sur le site)", command=lambda: self.ouvrir(cle)).pack(side="left")
        ttk.Button(b, text="Enregistrer la lettre (.docx)", command=sauver_lettre).pack(side="left", padx=4)
        ttk.Button(b, text="J'ai postulé : marquer comme envoyée",
                   command=lambda: (marquer_envoyee(), w.destroy())).pack(side="left", padx=4)
        ttk.Button(b, text="✉ Envoyer…", style="Gros.TButton", command=envoyer).pack(side="right")

    # ------------------------------------------------------------ Candidatures
    def _onglet_candidatures(self):
        f = ttk.Frame(self.onglets, padding=8)
        self.onglets.add(f, text="  📌 Suivi des candidatures  ")
        ttk.Label(f, text="Les lignes en jaune sont à relancer. Double-cliquez pour voir l'offre.").pack(anchor="w")
        cols = ("statut", "titre", "entreprise", "candidature", "relance", "en_ligne", "notes")
        noms = ("Statut", "Poste", "Entreprise", "Envoyée le", "Relance le", "En ligne", "Notes")
        self.arbre_c = self._tableau(f, cols, noms, (90, 300, 190, 90, 90, 70, 300))
        self.arbre_c.bind("<Double-1>", lambda e: self.details(self._selection(self.arbre_c)))
        self.arbre_c.bind("<Button-3>", self._clic_droit_suivi)
        b = ttk.Frame(f)
        b.pack(fill="x")
        ttk.Label(b, text="Nouveau statut :").pack(side="left")
        self.v_statut = tk.StringVar(value="Relancée")
        ttk.Combobox(b, textvariable=self.v_statut, values=STATUTS[1:], state="readonly", width=12).pack(side="left", padx=4)
        ttk.Button(b, text="Appliquer", command=self._changer_statut).pack(side="left")
        ttk.Button(b, text="Ajouter une note", command=self._note).pack(side="left", padx=8)
        ttk.Button(b, text="Retirer du suivi", command=lambda: self._changer_statut("")).pack(side="left")
        ttk.Button(b, text="Exporter en Excel", command=self.exporter).pack(side="right")

    def _clic_droit_suivi(self, e):
        cle = self._ligne_cliquee(self.arbre_c, e)
        if not cle:
            return
        une = "normal" if len(self.arbre_c.selection()) == 1 else "disabled"
        m = self._menu()
        m.add_command(label="Ouvrir l'offre", state=une if self._lignes[cle]["offre"].url else "disabled",
                      command=lambda: self.ouvrir(cle))
        m.add_command(label="Voir les détails", state=une, command=lambda: self.details(cle))
        m.add_command(label="✉ Préparer la candidature…", state=une, command=lambda: self.preparer(cle))
        m.add_command(label="Ajouter une note…", state=une, command=self._note)
        m.add_separator()
        for statut in STATUTS[1:]:
            m.add_command(label=f"Statut : {statut}", command=lambda x=statut: self._changer_statut(x))
        m.add_separator()
        m.add_command(label="Retirer du suivi", command=lambda: self._changer_statut(""))
        self._montrer_menu(m, e)

    def _rafraichir_candidatures(self, lignes):
        if not hasattr(self, "arbre_c"):
            return
        choisies = self.arbre_c.selection()
        self.arbre_c.delete(*self.arbre_c.get_children())
        self.arbre_c.valeurs = {}
        aujourdhui = date.today().isoformat()
        for d in sorted((d for d in lignes if d["statut"]), key=lambda d: d["candidature_le"] or "", reverse=True):
            o = d["offre"]
            a_relancer = d["statut"] == "Envoyée" and d["relance_le"] and d["relance_le"] <= aujourdhui
            self.arbre_c.valeurs[d["cle"]] = {
                "statut": STATUTS.index(d["statut"]) if d["statut"] in STATUTS else None,
                "titre": pertinence.normaliser(o.titre), "entreprise": pertinence.normaliser(o.entreprise),
                "candidature": d["candidature_le"], "relance": d["relance_le"], "en_ligne": d["en_ligne"],
                "notes": (d["notes"] or "").lower()}
            self.arbre_c.insert("", "end", iid=d["cle"], tags=("relance",) if a_relancer else (), values=(
                d["statut"], o.titre, o.entreprise, _fr(d["candidature_le"]), _fr(d["relance_le"]),
                d["en_ligne"], d["notes"]))
        self._appliquer_tri(self.arbre_c)
        self.arbre_c.selection_set([c for c in choisies if self.arbre_c.exists(c)])

    def _changer_statut(self, statut=None):
        cles = list(self.arbre_c.selection()) or None
        if cles is None:
            messagebox.showinfo("Sélection", "Sélectionnez une candidature.")
            return
        statut = self.v_statut.get() if statut is None else statut
        for cle in cles:
            champs = {"statut": statut}
            if statut == "Relancée":
                champs["relance_le"] = ""
            self.base.maj(cle, **champs)
        self.rafraichir()

    def _note(self):
        cle = self._selection(self.arbre_c)
        if not cle:
            return
        from tkinter import simpledialog
        n = simpledialog.askstring("Note", "Note (contact, date d'entretien…) :",
                                   initialvalue=self._lignes[cle]["notes"], parent=self)
        if n is not None:
            self.base.maj(cle, notes=n)
            self.rafraichir()

    def _rappels(self):
        aujourdhui = date.today().isoformat()
        dus = [d for d in self.base.lister() if d["statut"] == "Envoyée" and d["relance_le"] and d["relance_le"] <= aujourdhui]
        if dus:
            noms = "\n".join(f"• {d['offre'].titre} - {d['offre'].entreprise}" for d in dus[:8])
            messagebox.showinfo("Relances", f"{len(dus)} candidature(s) à relancer :\n\n{noms}\n\n"
                                "Voir l'onglet « Suivi des candidatures ».")

    # ----------------------------------------------------------------- LinkedIn
    def _onglet_linkedin(self):
        f = ttk.Frame(self.onglets, padding=12)
        self.onglets.add(f, text="  🔗 LinkedIn et autres sites  ")
        ttk.Label(f, wraplength=self._px(1100), justify="left", text=(
            "LinkedIn interdit les robots et bannit les comptes qui en utilisent : ce programme ne se connecte donc "
            "jamais à votre compte. Pour récupérer les offres LinkedIn sans risque :\n"
            "  1. Sur LinkedIn, créez une alerte emploi (recherche > « Créer une alerte »), envoi par e-mail.\n"
            "  2. Quand vous recevez l'alerte, enregistrez le mail en .eml (dans Outlook ou Thunderbird : "
            "glisser le mail sur le bureau) puis cliquez sur « Importer un e-mail d'alerte ».\n"
            "  3. Ou copiez simplement des liens d'offres (LinkedIn ou n'importe quel site) dans la zone ci-dessous."
        )).pack(anchor="w")
        b = ttk.Frame(f)
        b.pack(fill="x", pady=8)
        ttk.Button(b, text="Importer un e-mail d'alerte (.eml)", command=self._import_eml).pack(side="left")
        ttk.Button(b, text="Ajouter les liens collés", command=self._import_texte).pack(side="left", padx=6)
        self.zone_liens = tk.Text(f, height=10, wrap="word")
        self.zone_liens.pack(fill="both", expand=True)

        m = ttk.LabelFrame(f, text="Ajouter une offre à la main (tout site)", padding=8)
        m.pack(fill="x", pady=(10, 0))
        self.v_m = {k: tk.StringVar() for k in ("titre", "entreprise", "lieu", "url", "email", "contrat")}
        self.v_m["contrat"].set("CDI")
        for i, (k, lab) in enumerate([("titre", "Poste"), ("entreprise", "Entreprise"), ("lieu", "Lieu"),
                                      ("url", "Lien"), ("email", "E-mail recruteur")]):
            ttk.Label(m, text=lab + " :").grid(row=i // 3, column=(i % 3) * 2, sticky="e", padx=(8, 2))
            ttk.Entry(m, textvariable=self.v_m[k], width=32).grid(row=i // 3, column=(i % 3) * 2 + 1, sticky="w", pady=2)
        ttk.Combobox(m, textvariable=self.v_m["contrat"], values=config.CONTRATS, state="readonly",
                     width=12).grid(row=1, column=5, sticky="w")
        ttk.Button(m, text="Ajouter", command=self._ajout_manuel).grid(row=2, column=5, sticky="e", pady=4)

    def _ajouter(self, offres):
        if not offres:
            messagebox.showinfo("Import", "Aucune offre trouvée.")
            return
        recherche.recalculer(self.reglages, offres)  # souvent sur le titre seul : pas de description
        n = self.base.enregistrer(offres)
        self.rafraichir()
        messagebox.showinfo("Import", f"{len(offres)} offre(s) lue(s), {n} nouvelle(s). Voir la liste de l'onglet « Recherche ».")

    def _import_eml(self):
        chemins = filedialog.askopenfilenames(title="E-mails d'alerte", filetypes=[("E-mail", "*.eml"), ("Tout", "*.*")])
        offres = []
        for c in chemins:
            try:
                offres += linkedin.depuis_eml(c)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Import", f"{Path(c).name} : {e}")
        if chemins:
            self._ajouter(offres)

    def _import_texte(self):
        texte = self.zone_liens.get("1.0", "end")
        offres = linkedin.depuis_texte(texte)
        deja = {o.url for o in offres}
        for url in re.findall(r"https?://\S+", texte):
            if "linkedin.com" not in url and url not in deja:
                offres.append(Offre(source="Manuel", source_id=url, titre=url.split("/")[2], url=url))
        self._ajouter(offres)
        self.zone_liens.delete("1.0", "end")

    def _ajout_manuel(self):
        v = {k: s.get().strip() for k, s in self.v_m.items()}
        if not v["titre"]:
            messagebox.showwarning("Ajout", "Indiquez au moins l'intitulé du poste.")
            return
        o = Offre(source="Manuel", source_id=v["url"] or f"{v['titre']}|{v['entreprise']}", titre=v["titre"],
                  entreprise=v["entreprise"], lieu=v["lieu"], url=v["url"], email_contact=v["email"],
                  contrat=v["contrat"])
        self._ajouter([o])
        for k in ("titre", "entreprise", "lieu", "url", "email"):
            self.v_m[k].set("")

    # --------------------------------------------------------------- Paramètres
    def _onglet_parametres(self):
        conteneur = self.cadre_param = ttk.Frame(self.onglets)
        self.onglets.add(conteneur, text="  ⚙ Paramètres  ")
        bas = ttk.Frame(conteneur, padding=(8, 6))
        bas.pack(side="bottom", fill="x")  # toujours visible, quelle que soit la page
        ttk.Button(bas, text="Enregistrer les paramètres", style="Gros.TButton", command=self._sauver).pack(side="right")
        self.pages = ttk.Notebook(conteneur)
        self.pages.pack(fill="both", expand=True, padx=4, pady=(6, 0))

        def page(titre):
            p = PageDefilante(self.pages)
            self.pages.add(p, text=f"  {titre}  ")
            return p.corps

        self.v_p = {}

        def section(titre):
            s = ttk.LabelFrame(f, text=titre, padding=10)
            s.pack(fill="x", pady=6)
            s.columnconfigure(1, weight=1)
            return s

        def champ(s, cle, libelle, ligne, secret=False, largeur=50, bouton=None):
            ttk.Label(s, text=libelle).grid(row=ligne, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=str(self.reglages.get(cle, "")))
            ttk.Entry(s, textvariable=v, width=largeur, show="•" if secret else "").grid(row=ligne, column=1, sticky="w")
            if bouton:
                ttk.Button(s, text=bouton[0], command=bouton[1]).grid(row=ligne, column=2, padx=4)
            self.v_p[cle] = v

        f = page("Mon profil")
        s = section("Mon profil")
        champ(s, "nom", "Nom et prénom :", 0)
        champ(s, "telephone", "Téléphone :", 1)
        champ(s, "adresse", "Adresse de départ (domicile) :", 2, largeur=60)
        champ(s, "cv_path", "Mon CV (PDF ou Word) :", 3, largeur=60, bouton=("Choisir…", self._choisir_cv))
        champ(s, "competences", "Mes compétences (phrase pour la lettre) :", 4, largeur=80)

        s = section("Salaire")
        champ(s, "smic_mensuel_brut", "SMIC mensuel brut (35 h), à mettre à jour à chaque revalorisation :", 0, largeur=10)
        self._lien(s, "→ Montant officiel sur service-public.fr",
                   "https://www.service-public.fr/particuliers/vosdroits/F2300").grid(row=1, column=0, sticky="w")

        s = section("Carte et itinéraires")
        ttk.Label(s, wraplength=self._px(900), justify="left", text=(
            "Quand vous choisissez une offre, la position de votre adresse et celle de l'offre sont envoyées à un "
            "service libre et gratuit : Transitous (transports en commun) ou OSRM (voiture, vélo, à pied). Le fond de "
            "carte vient d'OpenStreetMap, qui voit donc la zone affichée. Votre nom et votre CV ne sont jamais "
            "envoyés. Google Maps ne s'ouvre que si vous cliquez sur son bouton.")).grid(row=0, column=0, sticky="w")

        f = page("Sites d'offres")
        s = section("Sources d'offres (clés gratuites)")
        champ(s, "adzuna_app_id", "Adzuna - App ID :", 0)
        champ(s, "adzuna_app_key", "Adzuna - App Key :", 1, secret=True)
        champ(s, "ft_client_id", "France Travail (organismes) - identifiant :", 2, largeur=60)
        champ(s, "ft_client_secret", "France Travail (organismes) - clé secrète :", 3, secret=True, largeur=60)
        champ(s, "navitia_key", "Navitia (trajets en transports en commun, facultatif) :", 4, secret=True, largeur=60)
        bz = ttk.Frame(s)
        bz.grid(row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Button(bz, text="Comment obtenir ma clé Adzuna ?", command=self._aide_adzuna).pack(side="left")
        ttk.Button(bz, text="Tester ma clé Adzuna", command=self._tester_adzuna).pack(side="left", padx=6)
        self.lbl_quota_param = ttk.Label(s, style="Discret.TLabel")
        self.lbl_quota_param.grid(row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))

        s = section("Créer mes clés")
        for i, (nom, url) in enumerate(LIENS_AIDE.items()):
            self._lien(s, f"→ {nom} : {url}", url).grid(row=i, column=0, sticky="w")

        s = section("Autres sites publics (sans clé)")
        self.v_csp = tk.BooleanVar(value=bool(self.reglages.get("csp_site")))
        self.v_meteojob = tk.BooleanVar(value=bool(self.reglages.get("meteojob_site")))
        ttk.Checkbutton(s, text="Choisir le service public (mairies, hôpitaux, État)", variable=self.v_csp).grid(
            row=0, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(s, text="Meteojob", variable=self.v_meteojob).grid(row=1, column=0, columnspan=3, sticky="w")
        ttk.Label(s, wraplength=self._px(900), justify="left", text=(
            "Ces deux sites autorisent la lecture automatique de leurs offres. Toutes les sources cochées sont lues en "
            f"même temps, avec une pause entre les pages et {choisir_service_public.PAGES_MAX} pages au plus par site : "
            "comptez 1 à 2 minutes. HelloWork, Indeed, LinkedIn et Welcome to the Jungle refusent les robots : "
            "ils s'ouvrent dans votre navigateur (onglet Recherche).")).grid(row=2, column=0, columnspan=3, sticky="w",
                                                                              pady=(4, 0))

        s = section("Sites d'entreprises (sans clé)")
        self.v_entreprises = {nom: tk.BooleanVar(value=nom in self.reglages["entreprises"]) for nom in entreprises.SITES}
        cases = ttk.Frame(s)
        cases.grid(row=0, column=0, columnspan=3, sticky="w")
        for nom, v in self.v_entreprises.items():
            ttk.Checkbutton(cases, text=nom, variable=v).pack(side="left", padx=(0, self._px(16)))
        ttk.Label(s, wraplength=self._px(900), justify="left", text=(
            "Offres lues directement sur le site de recrutement de l'entreprise, seulement dans votre rayon et en rapport "
            "avec vos mots-clés. Votre adresse de départ est nécessaire. Le programme s'arrête si un site refuse les "
            "robots. Pour une autre entreprise, collez l'adresse de sa page d'offres dans le bot, plus bas.")).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))

        s = section("France Travail (site public, sans clé)")
        self.v_ft_site = tk.BooleanVar(value=bool(self.reglages.get("ft_site")))
        ttk.Checkbutton(s, text="Lire aussi les offres du site France Travail", variable=self.v_ft_site).grid(
            row=0, column=0, sticky="w")
        ttk.Label(s, wraplength=self._px(900), justify="left", text=(
            "Le programme lit les pages métier que France Travail ouvre aux robots, pour votre département et ses "
            f"voisins : 20 offres par métier au plus, {francetravail_site.PAGES_MAX} pages par recherche (environ une "
            "minute). Seul un extrait de l'offre est lisible, sans le salaire, et certains métiers n'ont pas de page. "
            "Si le site refuse, le programme s'arrête. Votre adresse de départ est nécessaire. Option inutile si vous "
            "avez une clé France Travail.")).grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))

        s = section("Bot : pages d'offres à surveiller (sans clé)")
        ttk.Label(s, wraplength=self._px(900), justify="left", text=(
            "Collez une adresse par ligne : page « Recrutement » d'une entreprise, d'une mairie, d'un hôpital, ou page "
            "de résultats d'un site d'emploi. Le bot lit les offres qui correspondent à vos mots-clés, "
            f"{bot.PAGES_MAX} pages au maximum par recherche. Il s'arrête si le site refuse les robots ; vérifiez aussi "
            "ses conditions d'utilisation. LinkedIn est exclu.")).grid(row=0, column=0, columnspan=3, sticky="w")
        self.txt_bot = tk.Text(s, height=5, width=110, wrap="none", font=("Segoe UI", 10))
        self.txt_bot.grid(row=1, column=0, columnspan=3, sticky="we", pady=(4, 0))
        self.txt_bot.insert("1.0", "\n".join(self.reglages["bot_urls"]))

        f = page("Pertinence")
        s = section("Pertinence des offres")
        ttk.Label(s, wraplength=self._px(900), justify="left", text=(
            "Chaque offre reçoit un score de 0 à 100 : intitulé proche de votre recherche ou de vos anciens postes, "
            "compétences, outils, diplômes et langues de votre CV. Sous le minimum, l'offre est masquée (pas "
            "supprimée) : le lien « offres écartées (voir) » sous la liste les affiche.")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(s, text="Pertinence minimale :").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.v_seuil = tk.IntVar(value=int(self.reglages.get("seuil_pertinence", 40)))
        ligne = ttk.Frame(s)
        ligne.grid(row=1, column=1, sticky="w", pady=(6, 0))
        lbl_seuil = ttk.Label(ligne, width=4, text=str(self.v_seuil.get()))

        def seuil_change(v):
            self.v_seuil.set(int(float(v)))
            lbl_seuil.config(text=str(self.v_seuil.get()))
            self.reglages["seuil_pertinence"] = self.v_seuil.get()  # aperçu immédiat dans la liste
            self.rafraichir()
        ttk.Scale(ligne, from_=0, to=90, length=300, value=self.v_seuil.get(), command=seuil_change).pack(side="left")
        lbl_seuil.pack(side="left", padx=6)
        ttk.Button(ligne, text="Recalculer les scores (CV modifié)", command=self._recalculer).pack(side="left", padx=12)
        lien = ttk.Label(s, text="→ Ajouter des métiers, synonymes ou compétences (mon dictionnaire)",
                         style="Lien.TLabel", cursor="hand2")
        lien.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        lien.bind("<Button-1>", lambda e: os.startfile(pertinence.creer_fichier_personnel()))

        f = page("E-mail et lettre")
        s = section("Envoi des e-mails")
        champ(s, "smtp_email", "Mon adresse e-mail :", 0)
        champ(s, "smtp_password", "Mot de passe d'application :", 1, secret=True)
        champ(s, "smtp_server", "Serveur SMTP :", 2)
        champ(s, "smtp_port", "Port :", 3, largeur=8)
        ttk.Label(s, style="Discret.TLabel", text="Gmail : smtp.gmail.com, port 587.  Outlook/Hotmail : smtp-mail.outlook.com, "
                  "port 587.  Orange : smtp.orange.fr, port 465.").grid(row=4, column=0, columnspan=3, sticky="w")
        champ(s, "objet_mail", "Objet des e-mails ({poste}, {entreprise}) :", 5, largeur=60)
        champ(s, "relance_jours", "Relancer après (jours) :", 6, largeur=8)

        s = section("Modèle de lettre de motivation")
        ttk.Label(s, style="Discret.TLabel", text="Champs remplis automatiquement : {poste} {entreprise} {ville} {ville_phrase} "
                  "{competences} {mots_communs} {nom} {telephone}").grid(row=0, column=0, sticky="w")
        self.txt_modele = tk.Text(s, height=14, width=110, wrap="word", font=("Segoe UI", 10))
        self.txt_modele.grid(row=1, column=0, columnspan=3, sticky="we")
        self.txt_modele.insert("1.0", self.reglages["lettre_modele"])

        f = page("IA (facultatif)")
        s = section("Lettre rédigée par l'IA (facultatif, payant)")
        ttk.Label(s, wraplength=self._px(900), justify="left", text=(
            "Avec une clé Anthropic, le bouton « ✨ Rédiger avec l'IA » de la fenêtre de candidature écrit une lettre "
            "adaptée à chaque offre à partir de votre CV. L'offre, le CV et votre profil sont alors envoyés à "
            "Anthropic (l'entreprise qui fait l'IA Claude). Coût : quelques centimes par lettre, payés d'avance "
            "sur console.anthropic.com (Billing). Sans clé, le modèle de lettre (page « E-mail et lettre ») est utilisé.")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        champ(s, "anthropic_api_key", "Clé API Anthropic :", 1, secret=True, largeur=60)

        s = section("Avis de l'IA sur les offres (facultatif, payant)")
        self.v_ia_tri = tk.BooleanVar(value=bool(self.reglages.get("ia_reclasser")))
        ttk.Checkbutton(s, text="Avec une clé Anthropic : demander l'avis de l'IA sur les offres proches du minimum",
                        variable=self.v_ia_tri).grid(row=0, column=0, columnspan=3, sticky="w", pady=(6, 0))
        champ(s, "ia_appels_max", "Appels à l'IA au plus par recherche (10 offres par appel) :", 1, largeur=6)
        ttk.Label(s, style="Discret.TLabel", wraplength=self._px(900), justify="left", text=(
            "Le CV et ces offres sont alors envoyés à Anthropic. Environ 5 centimes par appel ; le coût estimé est "
            "écrit dans le journal. Sans clé, tout fonctionne sans IA.")).grid(row=2, column=0, columnspan=3, sticky="w")

        f = page("Recherche automatique")
        s = section("Recherche automatique chaque jour")
        ttk.Label(s, wraplength=self._px(900), justify="left", text=(
            "Windows lance la recherche tout seul chaque jour, avec les derniers critères de l'onglet Recherche. "
            "Si le PC est éteint à l'heure prévue, elle se fait au prochain démarrage. Une petite fenêtre "
            "s'affiche seulement s'il y a de nouvelles offres.")).grid(row=0, column=0, columnspan=3, sticky="w")
        champ(s, "auto_heure", "Heure (HH:MM) :", 1, largeur=8)
        ba = ttk.Frame(s)
        ba.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Button(ba, text="Activer / changer l'heure", command=self._activer_auto).pack(side="left")
        ttk.Button(ba, text="Désactiver", command=self._desactiver_auto).pack(side="left", padx=6)
        ttk.Button(ba, text="Voir le journal", command=self._journal_auto).pack(side="left")
        self.lbl_auto = ttk.Label(s, style="Discret.TLabel")
        self.lbl_auto.grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self._maj_lbl_auto()

        f = page("Affichage")
        s = section("Apparence")
        ttk.Checkbutton(s, text="Mode sombre", variable=self.v_sombre, command=self._changer_mode).grid(
            row=0, column=0, sticky="w")
        s = section("Colonnes de la liste des offres")
        cases = ttk.Frame(s)
        cases.grid(row=0, column=0, sticky="w")
        for i, (c, v) in enumerate((c, v) for c, v in self.v_colonnes.items() if c != "titre"):
            ttk.Checkbutton(cases, text=COLONNES[c][0], variable=v, command=self._choisir_colonnes).grid(
                row=i // 4, column=i % 4, sticky="w", padx=(0, 16))
        s = section("Raccourcis")
        for i, (touche, effet) in enumerate(RACCOURCIS):
            ttk.Label(s, text=touche, font=("Segoe UI", 9, "bold")).grid(row=i, column=0, sticky="w", padx=(0, 16), pady=1)
            ttk.Label(s, text=effet).grid(row=i, column=1, sticky="w")
        s = section("Mes données")
        self._lien(s, f"→ Dossier des données : {config.DATA_DIR}", config.DATA_DIR.as_uri()).grid(
            row=0, column=0, sticky="w")

    # ---- Adzuna : quota et aide
    def _maj_quota(self):
        q = adzuna.Quota(self.reglages)
        if self.reglages.get("adzuna_app_id"):
            self.lbl_quota.config(text=f"Quota Adzuna restant aujourd'hui : {q.restants()['jour']}")
        else:
            self.lbl_quota.config(text="Pas de clé Adzuna : voir Paramètres.")
        self.lbl_quota_param.config(text=q.texte() + "  (chaque utilisateur a son propre quota)")

    def _tester_adzuna(self):
        app_id, app_key = self.v_p["adzuna_app_id"].get().strip(), self.v_p["adzuna_app_key"].get().strip()
        if not (app_id and app_key):
            messagebox.showinfo("Adzuna", "Collez d'abord l'App ID et l'App Key.")
            return
        quota = adzuna.Quota(self.reglages)

        def fin(texte):
            self._maj_quota()
            self.statut.set(texte)
            messagebox.showinfo("Test de la clé Adzuna", texte)

        self.statut.set("Test de la clé Adzuna…")
        self._tache(lambda: adzuna.tester(app_id, app_key, quota), fin)

    def _aide_adzuna(self, bienvenue=False):
        w = self._fenetre("Obtenir ma clé Adzuna (gratuite)", 720, 660)
        w.transient(self)
        b = ttk.Frame(w, padding=8)
        b.pack(side="bottom", fill="x")
        t = tk.Text(w, wrap="word", font=("Segoe UI", 10), padx=14, pady=12, relief="flat")
        t.role = "lecture"
        sb = ttk.Scrollbar(w, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        t.tag_configure("h", font=("Segoe UI", 13, "bold"), spacing3=8)
        t.tag_configure("b", font=("Segoe UI", 10, "bold"))
        if bienvenue:
            t.insert("end", "Bienvenue !\n", "h")
            t.insert("end", "Pour que les offres arrivent dans le programme, il faut une clé Adzuna. "
                     "Elle est gratuite, ouverte aux particuliers, et se crée en 2 minutes. Ce n'est pas un compte "
                     "de candidat : seulement un code qui identifie le programme. Pensez aussi à remplir votre "
                     "profil dans l'onglet Paramètres.\n\n")
        t.insert("end", "Créer ma clé Adzuna\n", "h")
        etapes = [
            ("Ouvrez la page d'inscription", " avec le bouton en bas de cette fenêtre (developer.adzuna.com)."),
            ("User Information :", " choisissez un nom d'utilisateur, votre e-mail et un mot de passe."),
            ("Contact Details :", " « Organisation/Group Name » : votre nom (ex. « Particulier - Prénom Nom ») ; "
             "« Organisation/Group website » : l'adresse du programme sur GitHub ou n'importe quel site à vous ; "
             "« Your application » : Personal job search ; « Average Monthly Visitors » : N/A ; "
             "« Primary Geographic Market » : Europe ; « Primary Industry » : Career Services."),
            ("Acceptez les conditions", " puis validez. Connectez-vous ensuite (Login) : votre compte affiche "
             "l'« app_id » et l'« app_key »."),
            ("Collez-les ici", " dans Paramètres → Sites d'offres (Adzuna - App ID et App Key), cliquez sur "
             "« Tester ma clé Adzuna », puis sur « Enregistrer les paramètres »."),
        ]
        for i, (gras, reste) in enumerate(etapes, 1):
            t.insert("end", f"{i}. {gras}", "b")
            t.insert("end", reste + "\n\n")
        t.insert("end", "Bon à savoir\n", "h")
        t.insert("end", "• Le quota gratuit est d'environ 250 appels par jour et 2 500 par mois, par personne "
                 "(le chiffre exact est sur votre compte Adzuna). Une recherche en utilise 5 à 10, la recherche "
                 "du matin environ 5 : le programme compte les appels et s'arrête avant la limite.\n"
                 "• Ne partagez pas votre clé : chaque utilisateur du programme crée la sienne.\n")
        t.config(state="disabled")
        ttk.Button(b, text="Ouvrir la page d'inscription Adzuna", style="Gros.TButton",
                   command=lambda: webbrowser.open("https://developer.adzuna.com/signup")).pack(side="left")
        ttk.Button(b, text="Fermer", command=w.destroy).pack(side="right")

    def _maj_lbl_auto(self):
        etat = (f"✔ Activée, chaque jour à {self.reglages['auto_heure']}." if automatique.est_planifiee()
                else "Désactivée.")
        self.lbl_auto.config(text=f"{etat}  {automatique.texte_resume(automatique.dernier_resume())}")

    def _activer_auto(self):
        heure = self.v_p["auto_heure"].get().strip()
        try:
            h, m = automatique.verifier_heure(heure)
        except ValueError as e:
            messagebox.showerror("Heure", str(e))
            return
        if not config.source_configuree(self.reglages):
            messagebox.showwarning("Recherche automatique", "Ajoutez d'abord une clé Adzuna (ou France Travail), "
                                   "cochez un site public ou indiquez des pages à surveiller par le bot, puis cliquez sur « Enregistrer les paramètres ».")
            return
        self.reglages["auto_heure"] = f"{h:02d}:{m:02d}"
        self.v_p["auto_heure"].set(self.reglages["auto_heure"])
        config.save(self.reglages)
        try:
            automatique.planifier(self.reglages["auto_heure"])
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Recherche automatique", str(e))
            return
        self._maj_lbl_auto()
        messagebox.showinfo("Recherche automatique", f"C'est activé : recherche chaque jour à {self.reglages['auto_heure']}.\n\n"
                            "Elle utilise les critères de l'onglet Recherche tels qu'ils étaient à la dernière recherche.")

    def _desactiver_auto(self):
        try:
            automatique.deplanifier()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Recherche automatique", str(e))
            return
        self._maj_lbl_auto()
        self.statut.set("Recherche automatique désactivée.")

    def _journal_auto(self):
        f = automatique.fichier_journal()
        if not f.exists():
            messagebox.showinfo("Journal", "La recherche automatique n'a pas encore tourné.")
            return
        w = self._fenetre("Journal de la recherche automatique", 800, 500)
        t = tk.Text(w, wrap="word", font=("Consolas", 10))
        t.pack(fill="both", expand=True)
        t.insert("1.0", f.read_text(encoding="utf-8"))
        t.see("end")
        t.config(state="disabled")

    def _recalculer(self):
        reg = dict(self.reglages, cv_path=self.v_p["cv_path"].get().strip())
        self._tache(lambda: self._recalculer_anciennes(reg),
                    lambda _: (self.rafraichir(), self.statut.set("Scores recalculés.")))

    def _choisir_cv(self):
        p = filedialog.askopenfilename(title="Mon CV", filetypes=[("CV", "*.pdf *.docx *.txt")])
        if p:
            self.v_p["cv_path"].set(p)

    def _sauver(self):
        try:
            bot_urls = bot.adresses(self.txt_bot.get("1.0", "end"))
        except ValueError as e:
            messagebox.showerror("Pages à surveiller", str(e))
            return
        for cle, v in self.v_p.items():
            if cle == "auto_heure":  # enregistrée seulement par « Activer », pour rester fidèle à la tâche planifiée
                continue
            val = v.get().strip()
            if isinstance(config.DEFAULTS.get(cle), float):
                try:
                    val = float((val or "0").replace(",", "."))
                except ValueError:
                    messagebox.showerror("Valeur incorrecte", f"« {cle} » doit être un nombre.")
                    return
            elif isinstance(config.DEFAULTS.get(cle), int):
                try:
                    val = int(val or 0)
                except ValueError:
                    messagebox.showerror("Valeur incorrecte", f"« {cle} » doit être un nombre.")
                    return
            self.reglages[cle] = val
        self.reglages["bot_urls"] = bot_urls
        self.reglages["ft_site"] = self.v_ft_site.get()
        self.reglages["csp_site"], self.reglages["meteojob_site"] = self.v_csp.get(), self.v_meteojob.get()
        self.reglages["entreprises"] = [nom for nom, v in self.v_entreprises.items() if v.get()]
        self.reglages["seuil_pertinence"] = self.v_seuil.get()
        self.reglages["ia_reclasser"] = self.v_ia_tri.get()
        self.reglages["lettre_modele"] = self.txt_modele.get("1.0", "end").rstrip() + "\n"
        config.save(self.reglages)
        self._maj_lbl_cv()
        self._maj_salaire()
        self._maj_resume()  # adresse changée : nouveau trajet
        if self.reglages["cv_path"] and not Path(self.reglages["cv_path"]).exists():
            messagebox.showwarning("CV", "Le fichier du CV est introuvable.")
        self.statut.set("Paramètres enregistrés.")
        messagebox.showinfo("Paramètres", "Paramètres enregistrés.")


def _position(lieu: str) -> tuple[float, float] | None:
    """Coordonnées d'un lieu écrit « 93 - Bobigny » ou « Bobigny ». Appelé dans un thread (Internet)."""
    m = re.fullmatch(r"(\d{2,3}|2[AB]) - (\D+)", lieu.strip())
    g = geo.commune(m[2], m[1]) if m else geo.geocoder(lieu)
    return (g["lat"], g["lon"]) if g else None


def _duree(minutes: int) -> str:
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"


def _remplir_resume(t: tk.Text, d: dict, it: dict | None = None) -> None:
    """Texte commun au résumé (colonne de droite) et à la fenêtre « Détails »."""
    o = d["offre"]
    t.tag_configure("h", font=("Segoe UI", 12, "bold"), spacing3=6)
    t.tag_configure("b", font=("Segoe UI", 10, "bold"))
    t.insert("end", o.titre + "\n", "h")
    if d.get("ecartee"):
        t.tag_configure("gris", foreground="#888888", font=("Segoe UI", 10, "italic"))
        t.insert("end", f"Offre écartée : {d['ecartee']}.\n", "gris")
    if d.get("masquee"):
        t.tag_configure("gris", foreground="#888888", font=("Segoe UI", 10, "italic"))
        t.insert("end", "Offre masquée : cliquez sur « Réafficher » pour la remettre à sa place.\n", "gris")
    trajet = "inconnu" if o.trajet_min is None else f"{'environ ' if o.trajet_estime else ''}{int(o.trajet_min)} min"
    if it:
        trajet = f"{_duree(it['minutes'])} ({it['transport'].lower()})"
    sal = _salaire_mensuel(o)
    infos = [("Entreprise", o.entreprise), ("Lieu", o.lieu), ("Trajet", trajet),
             ("Contrat", f"{o.contrat} {o.contrat_detail}".strip()),
             ("Salaire", (f"{sal} brut / mois" if sal else "") or o.salaire_texte or "non indiqué"),
             ("Source", o.source + (f" (publiée le {_fr(o.date_publication)})" if o.date_publication else "")),
             ("Contact", o.email_contact),
             ("Score", f"{int(o.score)}/100"),
             ("Pourquoi", o.pourquoi or ", ".join(o.mots_communs)),
             ("Absent du CV", ", ".join(o.manquantes) + (" (d'après l'extrait)" if o.manquantes and
                                                          o.source == francetravail_site.SOURCE else "")),
             ("Avis de l'IA", "" if o.ia_pertinent is None else
              f"{'correspond' if o.ia_pertinent else 'ne correspond pas'}" + (f" : {o.ia_raison}" if o.ia_raison else "")),
             ("Toujours en ligne", d["en_ligne"]), ("Candidature", d["statut"] or "aucune")]
    for k, v in infos:
        if v:
            t.insert("end", f"{k} : ", "b")
            if k == "Score":
                fond = couleurs.couleur(o.score)
                t.tag_configure("score", background=fond, foreground=couleurs.texte_sur(fond), font=("Segoe UI", 10, "bold"))
                t.insert("end", f" {v} ", "score")
                t.insert("end", "\n")
            else:
                t.insert("end", f"{v}\n")
    if it:
        t.insert("end", "\nTrajet en détail\n", "b")
        for e in it["etapes"]:
            t.insert("end", f"• {itineraire.texte_etape(e)}\n")
        t.insert("end", ("Départ un jour de semaine à 8 h. " if it["transport"] == "Transports en commun" else "")
                 + ("Arrivée au centre de la commune : l'annonce ne donne pas l'adresse exacte.\n"
                    if o.source in COMMUNE_SEULE and not re.search(r"\d.*\d{5}", o.lieu) else
                    "Arrivée à la position donnée par l'annonce, parfois approximative.\n"))
    if o.source == francetravail_site.SOURCE:
        t.insert("end", "\nExtrait seulement : cliquez sur « Ouvrir l'offre » pour le texte complet, le salaire et le "
                        "contact.\n", "b")
    t.insert("end", "\n" + (o.description or "(Description non disponible : cliquez sur « Ouvrir l'offre ».)"))


def _salaire_mensuel(o) -> str:
    if not o.salaire_min:
        return ""
    lo, hi = round(o.salaire_min / 12), round((o.salaire_max or o.salaire_min) / 12)
    return (f"{lo:,} €" if lo == hi else f"{lo:,} - {hi:,} €").replace(",", " ")


def _fr(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and len(iso) >= 10 else ""


def _fr_court(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[2:4]}" if iso and len(iso) >= 10 else ""


def _nom_fichier(t):
    return "".join(c for c in t if c.isalnum() or c in " -_").strip()[:60] or "lettre"


def main():
    App().mainloop()
