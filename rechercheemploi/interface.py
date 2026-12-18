"""Fenêtre principale du programme."""
import os
import queue
import threading
import tkinter as tk
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from tkinter import ttk, filedialog, messagebox

from . import config, candidature, excel, recherche, verification, cv, automatique, redaction_ia, geo, liens, __version__
from .models import Offre
from .sources import linkedin, francetravail, adzuna
from .stockage import Stockage, STATUTS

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
        self.geometry("1400x820")
        self.minsize(1150, 640)
        self.reglages = config.load()
        self.base = Stockage()
        self.q = queue.Queue()
        self._stop = False
        self._occupe = False

        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Treeview", rowheight=24)
        style.configure("Gros.TButton", font=("Segoe UI", 11, "bold"), padding=8)

        self.onglets = ttk.Notebook(self)
        self.onglets.pack(fill="both", expand=True, padx=6, pady=6)
        self._onglet_principal()
        self._onglet_candidatures()
        self._onglet_linkedin()
        self._onglet_parametres()

        self.statut = tk.StringVar(value="Prêt.")
        bas = ttk.Frame(self)
        bas.pack(fill="x", padx=6, pady=(0, 6))
        ttk.Label(bas, textvariable=self.statut).pack(side="left")
        self.barre = ttk.Progressbar(bas, length=220, mode="determinate")
        self.barre.pack(side="right")

        self.rafraichir()
        self._maj_quota()
        resume = automatique.dernier_resume()
        if resume:
            self.journal.insert("end", automatique.texte_resume(resume) + "\n")
            if resume["nouvelles"]:
                self.journal.insert("end", "Les nouvelles offres du jour sont en gras dans la liste.\n")
        self.after(150, self._pomper)
        self.after(600, self._rappels)
        if not (self.reglages["ft_client_id"] or self.reglages["adzuna_app_id"]):
            self.onglets.select(self.cadre_param)
            self.after(800, lambda: self._aide_adzuna(bienvenue=True))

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
        l = ttk.Label(parent, text=texte, foreground="#0563C1", cursor="hand2")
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
        ttk.Entry(crit, textvariable=self.v_mots, width=42).grid(row=1, column=0, columnspan=2, sticky="we", pady=(0, 6))
        ttk.Label(crit, text="Distance max (km) :").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(crit, from_=0, to=200, increment=5, textvariable=self.v_rayon, width=7).grid(row=2, column=1, sticky="w")
        ttk.Label(crit, text="Trajet max (min) :").grid(row=3, column=0, sticky="w")
        ttk.Spinbox(crit, from_=0, to=240, increment=5, textvariable=self.v_trajet, width=7).grid(row=3, column=1, sticky="w")
        ttk.Label(crit, text="Transport :").grid(row=4, column=0, sticky="w")
        ttk.Combobox(crit, textvariable=self.v_transport, values=config.TRANSPORTS, state="readonly",
                     width=22).grid(row=4, column=1, sticky="w", pady=2)

        ttk.Label(crit, text="Salaire :").grid(row=5, column=0, sticky="w", pady=(6, 0))
        ttk.Combobox(crit, textvariable=self.v_sal_mode, values=config.MODES_SALAIRE, state="readonly",
                     width=20).grid(row=5, column=1, sticky="w", pady=(6, 0))
        sf = ttk.Frame(crit)
        sf.grid(row=6, column=0, columnspan=2, sticky="w", pady=2)
        self.lbl_de = ttk.Label(sf, text="de")
        self.sp_min = ttk.Spinbox(sf, from_=0, to=200000, increment=100, textvariable=self.v_sal_min, width=7)
        self.lbl_a = ttk.Label(sf, text="à")
        self.sp_max = ttk.Spinbox(sf, from_=0, to=200000, increment=100, textvariable=self.v_sal_max, width=7)
        self.cb_unite = ttk.Combobox(sf, textvariable=self.v_sal_unite, values=config.UNITES_SALAIRE,
                                     state="readonly", width=12)
        for w in (self.lbl_de, self.sp_min, self.lbl_a, self.sp_max, self.cb_unite):
            w.pack(side="left", padx=1)
        self.lbl_smic = ttk.Label(crit, foreground="#555")
        self.lbl_smic.grid(row=7, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(crit, text="Garder les offres sans salaire indiqué", variable=self.v_inconnu).grid(
            row=8, column=0, columnspan=2, sticky="w")
        self.v_sal_mode.trace_add("write", lambda *a: self._maj_salaire())
        self.v_sal_unite.trace_add("write", lambda *a: self._maj_salaire())
        self._maj_salaire()

        ttk.Label(crit, text="Contrats acceptés :").grid(row=9, column=0, columnspan=2, sticky="w", pady=(6, 0))
        cf = ttk.Frame(crit)
        cf.grid(row=10, column=0, columnspan=2, sticky="w")
        for i, (c, v) in enumerate(self.v_contrats.items()):
            ttk.Checkbutton(cf, text=c, variable=v).grid(row=i // 3, column=i % 3, sticky="w", padx=(0, 10))
        crit.columnconfigure(1, weight=1)

        cvf = ttk.LabelFrame(parent, text="📎 Mon CV", padding=8)
        cvf.pack(fill="x", padx=(0, 6), pady=(6, 0))
        self.lbl_cv = ttk.Label(cvf, text="", wraplength=290, justify="left")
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
        self.lbl_quota = ttk.Label(parent, foreground="#666")
        self.lbl_quota.pack(anchor="w", padx=(0, 6), pady=(0, 6))

        sites = ttk.LabelFrame(parent, text="Chercher aussi sur (sans compte)", padding=8)
        sites.pack(fill="x", padx=(0, 6))
        for i, nom in enumerate(liens.SITES):
            ttk.Button(sites, text=nom, command=lambda n=nom: self._ouvrir_site(n)).grid(
                row=i // 2, column=i % 2, sticky="we", padx=2, pady=2)
        sites.columnconfigure((0, 1), weight=1)

        self.journal = tk.Text(parent, height=6, width=40, wrap="word", font=("Consolas", 9))
        self.journal.pack(fill="both", expand=True, padx=(0, 6), pady=(8, 0))
        self.journal.insert("end", "Les offres trouvées apparaissent dans la liste du milieu.\n")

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

    def _ouvrir_site(self, nom):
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
            webbrowser.open(liens.liens_recherche(termes[0], ville, rayon, lieu.get("insee", ""))[nom])

        threading.Thread(target=ouvrir, daemon=True).start()
        if len(termes) > 1:
            self.statut.set(f"{nom} : recherche « {termes[0]} » (le premier mot-clé de la liste).")

    def _lire_criteres(self):
        r = self.reglages
        try:
            r.update(mots_cles=self.v_mots.get(), rayon_km=int(self.v_rayon.get()),
                     salaire_mode=self.v_sal_mode.get(), salaire_unite=self.v_sal_unite.get(),
                     salaire_min=int(self.v_sal_min.get()), salaire_max=int(self.v_sal_max.get()),
                     trajet_max_min=int(self.v_trajet.get()),
                     transport=self.v_transport.get(), garder_salaire_inconnu=self.v_inconnu.get(),
                     contrats=[c for c, v in self.v_contrats.items() if v.get()])
        except (tk.TclError, ValueError):
            messagebox.showerror("Valeur incorrecte", "La distance, le salaire et le trajet doivent être des nombres.")
            return False
        if r["salaire_mode"].startswith("Tranche") and r["salaire_max"] and r["salaire_max"] < r["salaire_min"]:
            messagebox.showerror("Tranche de salaire", "Le salaire maximum doit être supérieur au minimum.")
            return False
        config.save(r)
        return True

    def lancer_recherche(self):
        if not self._lire_criteres():
            return
        self.journal.delete("1.0", "end")
        reg = dict(self.reglages)

        def travail():
            offres = recherche.lancer(reg, journal=self.log, stop=lambda: self._stop)
            return offres, self.base.enregistrer(offres)

        def fin(res):
            offres, nouvelles = res
            self.log(f"✔ Terminé : {len(offres)} offres retenues, dont {nouvelles} nouvelles.")
            self.rafraichir()
            self._maj_quota()

        self._tache(travail, fin)

    # ---- colonne du milieu : les offres
    def _colonne_offres(self, parent):
        cadre = ttk.LabelFrame(parent, text="Offres", padding=6)
        cadre.pack(fill="both", expand=True, padx=6)
        haut = ttk.Frame(cadre)
        haut.pack(fill="x")
        ttk.Label(haut, text="Filtrer :").pack(side="left")
        self.v_filtre = tk.StringVar()
        self.v_filtre.trace_add("write", lambda *a: self.rafraichir())
        ttk.Entry(haut, textvariable=self.v_filtre, width=22).pack(side="left", padx=4)
        self.v_cacher_exp = tk.BooleanVar(value=True)
        ttk.Checkbutton(haut, text="Cacher les expirées", variable=self.v_cacher_exp,
                        command=self.rafraichir).pack(side="left", padx=6)
        self.v_nouvelles = tk.BooleanVar(value=False)
        ttk.Checkbutton(haut, text="Sans candidature", variable=self.v_nouvelles,
                        command=self.rafraichir).pack(side="left")

        cols = ("score", "titre", "entreprise", "lieu", "trajet", "salaire", "statut")
        noms = ("Score", "Titre", "Entreprise", "Lieu", "Trajet", "Salaire / mois", "Statut")
        larg = (48, 200, 120, 110, 48, 100, 70)
        self.arbre = self._tableau(cadre, cols, noms, larg)
        self.arbre.bind("<Double-1>", lambda e: self.details())
        self.arbre.bind("<<TreeviewSelect>>", lambda e: self._maj_resume())

        b = ttk.Frame(cadre)
        b.pack(fill="x")
        self.lbl_nb = ttk.Label(b, text="", foreground="#555")
        self.lbl_nb.pack(side="left")
        ttk.Button(b, text="Exporter en Excel", command=self.exporter).pack(side="right")
        ttk.Button(b, text="Vérifier si elles existent toujours", command=self.verifier).pack(side="right", padx=4)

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
        zone = ttk.Frame(cadre)
        zone.pack(fill="both", expand=True)
        self.resume = tk.Text(zone, width=44, wrap="word", font=("Segoe UI", 10), padx=8, pady=8,
                              relief="flat", background="#FAFAFA", cursor="arrow")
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
            _remplir_resume(t, d)
        else:
            t.insert("end", f"{len(sel)} offres sélectionnées." if sel else
                     "Sélectionnez une offre dans la liste pour voir son résumé ici.")
        t.config(state="disabled")
        etat = "normal" if d else "disabled"
        for w in (self.bt_postuler, self.bt_ouvrir):
            w.config(state=etat)
        self.bt_masquer.config(state="normal" if sel else "disabled")

    def _tableau(self, parent, cols, noms, larg):
        cadre = ttk.Frame(parent)
        cadre.pack(fill="both", expand=True, pady=6)
        arbre = ttk.Treeview(cadre, columns=cols, show="headings", selectmode="extended")
        for c, n, w in zip(cols, noms, larg):
            arbre.heading(c, text=n, command=lambda c=c, a=arbre: self._trier(a, c))
            arbre.column(c, width=w, anchor="center" if w < 100 else "w")
        sb = ttk.Scrollbar(cadre, orient="vertical", command=arbre.yview)
        arbre.configure(yscrollcommand=sb.set)
        arbre.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        arbre.tag_configure("expiree", foreground="#999999")
        arbre.tag_configure("relance", background="#FFF2CC")
        arbre.tag_configure("top", foreground="#1E7B34")
        arbre.tag_configure("nouvelle", font=("Segoe UI", 9, "bold"))
        return arbre

    def _trier(self, arbre, col):
        inverse = getattr(arbre, "_tri", None) == col
        arbre._tri = None if inverse else col

        def cle(iid):
            v = arbre.set(iid, col).lstrip("~")
            try:
                return (0, float(v))
            except ValueError:
                return (1, v.lower())

        ids = sorted(arbre.get_children(""), key=cle, reverse=inverse)
        for i, iid in enumerate(ids):
            arbre.move(iid, "", i)

    def rafraichir(self):
        lignes = self.base.lister()
        self._lignes = {d["cle"]: d for d in lignes}
        gardees = [c for c in self.arbre.selection() if c in self._lignes]
        filtre = self.v_filtre.get().lower() if hasattr(self, "v_filtre") else ""
        aujourdhui = date.today().isoformat()
        self.arbre.delete(*self.arbre.get_children())
        n = 0
        for d in sorted(lignes, key=lambda d: -d["offre"].score):
            o = d["offre"]
            if self.v_cacher_exp.get() and d["en_ligne"] == "Non":
                continue
            if self.v_nouvelles.get() and d["statut"]:
                continue
            if filtre and filtre not in f"{o.titre} {o.entreprise} {o.lieu} {o.source}".lower():
                continue
            trajet = "" if o.trajet_min is None else (f"~{int(o.trajet_min)}" if o.trajet_estime else str(int(o.trajet_min)))
            sal = _salaire_mensuel(o) or o.salaire_texte
            tags = ("expiree",) if d["en_ligne"] == "Non" else (("top",) if o.score >= 70 else ())
            if d["ajoutee_le"] == aujourdhui and not d["statut"]:
                tags += ("nouvelle",)
            self.arbre.insert("", "end", iid=d["cle"], tags=tags, values=(
                int(o.score), o.titre, o.entreprise, o.lieu, trajet, sal, d["statut"]))
            n += 1
        gardees = [c for c in gardees if self.arbre.exists(c)]
        if gardees:
            self.arbre.selection_set(gardees)
        self._maj_resume()
        self.lbl_nb.config(text=f"{n} offres affichées   (gras = nouvelle aujourd'hui, ~ = trajet estimé)")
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
        w = tk.Toplevel(self)
        w.title(o.titre)
        w.geometry("760x600")
        t = tk.Text(w, wrap="word", font=("Segoe UI", 10), padx=10, pady=10)
        t.pack(fill="both", expand=True)
        _remplir_resume(t, d)
        t.config(state="disabled")
        b = ttk.Frame(w, padding=6)
        b.pack(fill="x")
        ttk.Button(b, text="Ouvrir l'offre", command=lambda: self.ouvrir(cle)).pack(side="left")
        ttk.Button(b, text="✉ Préparer la candidature", command=lambda: (w.destroy(), self.preparer(cle))).pack(side="left", padx=6)
        ttk.Button(b, text="Fermer", command=w.destroy).pack(side="right")

    def masquer(self):
        sel = self._selection(une=False)
        if sel:
            for cle in sel:
                self.base.maj(cle, masquee=1)
            self.rafraichir()

    def exporter(self):
        chemin = filedialog.asksaveasfilename(
            title="Exporter en Excel", defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
            initialdir=str(config.DATA_DIR), initialfile=f"offres_{date.today().isoformat()}.xlsx")
        if not chemin:
            return
        lignes = sorted(self.base.lister(), key=lambda d: -d["offre"].score)
        try:
            excel.exporter(lignes, chemin)
        except PermissionError:
            messagebox.showerror("Fichier ouvert", "Impossible d'écrire le fichier : est-il ouvert dans Excel ?")
            return
        if messagebox.askyesno("Export terminé", f"{len(lignes)} offres exportées.\nOuvrir le fichier ?"):
            os.startfile(chemin) if hasattr(os, "startfile") else webbrowser.open(Path(chemin).as_uri())

    def verifier(self):
        sel = list(self.arbre.selection())
        lignes = [self._lignes[c] for c in sel] if sel else [d for d in self._lignes.values() if d["en_ligne"] != "Non"]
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
        w = tk.Toplevel(self)
        w.title(f"Candidature - {o.titre}")
        w.geometry("900x700")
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
            ttk.Label(c, foreground="#9C5700", text="Pas d'adresse e-mail dans l'offre : postulez sur le site avec "
                      "« Ouvrir l'offre », ou saisissez l'adresse du recruteur si vous la connaissez.", wraplength=860).pack(anchor="w")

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
        b = ttk.Frame(f)
        b.pack(fill="x")
        ttk.Label(b, text="Nouveau statut :").pack(side="left")
        self.v_statut = tk.StringVar(value="Relancée")
        ttk.Combobox(b, textvariable=self.v_statut, values=STATUTS[1:], state="readonly", width=12).pack(side="left", padx=4)
        ttk.Button(b, text="Appliquer", command=self._changer_statut).pack(side="left")
        ttk.Button(b, text="Ajouter une note", command=self._note).pack(side="left", padx=8)
        ttk.Button(b, text="Retirer du suivi", command=lambda: self._changer_statut("")).pack(side="left")
        ttk.Button(b, text="Exporter en Excel", command=self.exporter).pack(side="right")

    def _rafraichir_candidatures(self, lignes):
        if not hasattr(self, "arbre_c"):
            return
        self.arbre_c.delete(*self.arbre_c.get_children())
        aujourdhui = date.today().isoformat()
        for d in sorted((d for d in lignes if d["statut"]), key=lambda d: d["candidature_le"] or "", reverse=True):
            o = d["offre"]
            a_relancer = d["statut"] == "Envoyée" and d["relance_le"] and d["relance_le"] <= aujourdhui
            self.arbre_c.insert("", "end", iid=d["cle"], tags=("relance",) if a_relancer else (), values=(
                d["statut"], o.titre, o.entreprise, _fr(d["candidature_le"]), _fr(d["relance_le"]),
                d["en_ligne"], d["notes"]))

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
        ttk.Label(f, wraplength=1100, justify="left", text=(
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
        cv_txt = ""
        try:
            cv_txt = cv.lire_cv(self.reglages["cv_path"])
        except Exception:
            pass
        for o in offres:  # score sur le titre seul (pas de description disponible), sans écraser les autres
            cv.scorer(cv_txt, self.reglages["mots_cles"].replace(";", " "), [o])
            o.score = min(o.score, 50) if o.mots_communs else 0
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
        import re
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
        toile = tk.Canvas(conteneur, highlightthickness=0)
        sb = ttk.Scrollbar(conteneur, orient="vertical", command=toile.yview)
        f = ttk.Frame(toile, padding=12)
        f.bind("<Configure>", lambda e: toile.configure(scrollregion=toile.bbox("all")))
        toile.create_window((0, 0), window=f, anchor="nw")
        toile.configure(yscrollcommand=sb.set)
        toile.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        toile.bind_all("<MouseWheel>", lambda e: toile.yview_scroll(int(-e.delta / 120), "units")
                       if self.onglets.select() == str(conteneur) else None)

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

        s = section("Mon profil")
        champ(s, "nom", "Nom et prénom :", 0)
        champ(s, "telephone", "Téléphone :", 1)
        champ(s, "adresse", "Adresse de départ (domicile) :", 2, largeur=60)
        champ(s, "cv_path", "Mon CV (PDF ou Word) :", 3, largeur=60, bouton=("Choisir…", self._choisir_cv))
        champ(s, "competences", "Mes compétences (phrase pour la lettre) :", 4, largeur=80)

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
        self.lbl_quota_param = ttk.Label(s, foreground="#555")
        self.lbl_quota_param.grid(row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))

        s = section("Envoi des e-mails")
        champ(s, "smtp_email", "Mon adresse e-mail :", 0)
        champ(s, "smtp_password", "Mot de passe d'application :", 1, secret=True)
        champ(s, "smtp_server", "Serveur SMTP :", 2)
        champ(s, "smtp_port", "Port :", 3, largeur=8)
        ttk.Label(s, foreground="#555", text="Gmail : smtp.gmail.com, port 587.  Outlook/Hotmail : smtp-mail.outlook.com, "
                  "port 587.  Orange : smtp.orange.fr, port 465.").grid(row=4, column=0, columnspan=3, sticky="w")
        champ(s, "objet_mail", "Objet des e-mails ({poste}, {entreprise}) :", 5, largeur=60)
        champ(s, "relance_jours", "Relancer après (jours) :", 6, largeur=8)

        s = section("Recherche automatique chaque jour")
        ttk.Label(s, wraplength=900, justify="left", text=(
            "Windows lance la recherche tout seul chaque jour, avec les derniers critères de l'onglet Recherche. "
            "Si le PC est éteint à l'heure prévue, elle se fait au prochain démarrage. Une petite fenêtre "
            "s'affiche seulement s'il y a de nouvelles offres.")).grid(row=0, column=0, columnspan=3, sticky="w")
        champ(s, "auto_heure", "Heure (HH:MM) :", 1, largeur=8)
        ba = ttk.Frame(s)
        ba.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Button(ba, text="Activer / changer l'heure", command=self._activer_auto).pack(side="left")
        ttk.Button(ba, text="Désactiver", command=self._desactiver_auto).pack(side="left", padx=6)
        ttk.Button(ba, text="Voir le journal", command=self._journal_auto).pack(side="left")
        self.lbl_auto = ttk.Label(s, foreground="#555")
        self.lbl_auto.grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self._maj_lbl_auto()

        s = section("Salaire")
        champ(s, "smic_mensuel_brut", "SMIC mensuel brut (35 h), à mettre à jour à chaque revalorisation :", 0, largeur=10)
        self._lien(s, "→ Montant officiel sur service-public.fr",
                   "https://www.service-public.fr/particuliers/vosdroits/F2300").grid(row=1, column=0, sticky="w")

        s = section("Modèle de lettre de motivation")
        ttk.Label(s, foreground="#555", text="Champs remplis automatiquement : {poste} {entreprise} {ville} {ville_phrase} "
                  "{competences} {mots_communs} {nom} {telephone}").grid(row=0, column=0, sticky="w")
        self.txt_modele = tk.Text(s, height=14, width=110, wrap="word", font=("Segoe UI", 10))
        self.txt_modele.grid(row=1, column=0, columnspan=3, sticky="we")
        self.txt_modele.insert("1.0", self.reglages["lettre_modele"])

        s = section("Lettre rédigée par l'IA (facultatif, payant)")
        ttk.Label(s, wraplength=900, justify="left", text=(
            "Avec une clé Anthropic, le bouton « ✨ Rédiger avec l'IA » de la fenêtre de candidature écrit une lettre "
            "adaptée à chaque offre à partir de votre CV. L'offre, le CV et votre profil sont alors envoyés à "
            "Anthropic (l'entreprise qui fait l'IA Claude). Coût : quelques centimes par lettre, payés d'avance "
            "sur console.anthropic.com (Billing). Sans clé, le modèle de lettre ci-dessous est utilisé.")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        champ(s, "anthropic_api_key", "Clé API Anthropic :", 1, secret=True, largeur=60)

        s = section("Créer mes clés")
        for i, (nom, url) in enumerate(LIENS_AIDE.items()):
            self._lien(s, f"→ {nom} : {url}", url).grid(row=i, column=0, sticky="w")
        self._lien(s, f"→ Dossier des données : {config.DATA_DIR}", config.DATA_DIR.as_uri()).grid(
            row=len(LIENS_AIDE), column=0, sticky="w", pady=(6, 0))

        ttk.Button(f, text="Enregistrer les paramètres", style="Gros.TButton", command=self._sauver).pack(anchor="e", pady=8)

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
        w = tk.Toplevel(self)
        w.title("Obtenir ma clé Adzuna (gratuite)")
        w.geometry("720x660")
        w.transient(self)
        b = ttk.Frame(w, padding=8)
        b.pack(side="bottom", fill="x")
        t = tk.Text(w, wrap="word", font=("Segoe UI", 10), padx=14, pady=12, relief="flat", background="#FAFAFA")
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
            ("Collez-les ici", " dans Paramètres → Sources d'offres (Adzuna - App ID et App Key), cliquez sur "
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
        if not (self.reglages["ft_client_id"] or self.reglages["adzuna_app_id"]):
            messagebox.showwarning("Recherche automatique", "Ajoutez d'abord une clé Adzuna (ou France Travail), "
                                   "puis cliquez sur « Enregistrer les paramètres ».")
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
        w = tk.Toplevel(self)
        w.title("Journal de la recherche automatique")
        w.geometry("800x500")
        t = tk.Text(w, wrap="word", font=("Consolas", 10))
        t.pack(fill="both", expand=True)
        t.insert("1.0", f.read_text(encoding="utf-8"))
        t.see("end")
        t.config(state="disabled")

    def _choisir_cv(self):
        p = filedialog.askopenfilename(title="Mon CV", filetypes=[("CV", "*.pdf *.docx *.txt")])
        if p:
            self.v_p["cv_path"].set(p)

    def _sauver(self):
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
        self.reglages["lettre_modele"] = self.txt_modele.get("1.0", "end").rstrip() + "\n"
        config.save(self.reglages)
        self._maj_lbl_cv()
        self._maj_salaire()
        if self.reglages["cv_path"] and not Path(self.reglages["cv_path"]).exists():
            messagebox.showwarning("CV", "Le fichier du CV est introuvable.")
        self.statut.set("Paramètres enregistrés.")
        messagebox.showinfo("Paramètres", "Paramètres enregistrés.")


def _remplir_resume(t: tk.Text, d: dict) -> None:
    """Texte commun au résumé (colonne de droite) et à la fenêtre « Détails »."""
    o = d["offre"]
    t.tag_configure("h", font=("Segoe UI", 12, "bold"), spacing3=6)
    t.tag_configure("b", font=("Segoe UI", 10, "bold"))
    t.insert("end", o.titre + "\n", "h")
    trajet = "inconnu" if o.trajet_min is None else f"{'environ ' if o.trajet_estime else ''}{int(o.trajet_min)} min"
    sal = _salaire_mensuel(o)
    infos = [("Entreprise", o.entreprise), ("Lieu", o.lieu), ("Trajet", trajet),
             ("Contrat", f"{o.contrat} {o.contrat_detail}".strip()),
             ("Salaire", (f"{sal} brut / mois" if sal else "") or o.salaire_texte or "non indiqué"),
             ("Source", o.source + (f" (publiée le {_fr(o.date_publication)})" if o.date_publication else "")),
             ("Contact", o.email_contact),
             ("Score", f"{int(o.score)}/100" + (f"  -  en commun avec le CV : {', '.join(o.mots_communs)}"
                                                  if o.mots_communs else "")),
             ("Toujours en ligne", d["en_ligne"]), ("Candidature", d["statut"] or "aucune")]
    for k, v in infos:
        if v:
            t.insert("end", f"{k} : ", "b")
            t.insert("end", f"{v}\n")
    t.insert("end", "\n" + (o.description or "(Description non disponible : cliquez sur « Ouvrir l'offre ».)"))


def _salaire_mensuel(o) -> str:
    if not o.salaire_min:
        return ""
    lo, hi = round(o.salaire_min / 12), round((o.salaire_max or o.salaire_min) / 12)
    return (f"{lo:,} €" if lo == hi else f"{lo:,} - {hi:,} €").replace(",", " ")


def _fr(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and len(iso) >= 10 else ""


def _nom_fichier(t):
    return "".join(c for c in t if c.isalnum() or c in " -_").strip()[:60] or "lettre"


def main():
    App().mainloop()
