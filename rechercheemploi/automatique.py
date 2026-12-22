"""Recherche automatique quotidienne : tâche planifiée Windows + exécution sans fenêtre (`lancer.py --auto`)."""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from . import config, pertinence, recherche
from .stockage import Stockage

NOM_TACHE = "RechercheEmploi - recherche du matin"


def fichier_resume() -> Path:
    return config.DATA_DIR / "derniere_recherche_auto.json"


def fichier_journal() -> Path:
    return config.DATA_DIR / "recherche_auto.log"

_SANS_CONSOLE = 0x08000000  # CREATE_NO_WINDOW : pas de fenêtre noire qui clignote


# ------------------------------------------------------------------ exécution
def executer(reglages: dict | None = None, base: Stockage | None = None) -> dict:
    """Lance la recherche avec les critères enregistrés et renvoie un résumé (aussi écrit sur disque)."""
    lignes_journal: list[str] = []
    resume = {"date": datetime.now().isoformat(timespec="minutes"), "retenues": 0, "nouvelles": [], "erreur": ""}
    try:
        reglages = reglages or config.load()
        base = base or Stockage()
        deja = base.cles()
        offres = recherche.lancer(reglages, journal=lignes_journal.append, jours_max=3, avis_ia=base.avis_ia())  # seulement les nouveautés
        base.enregistrer(offres)
        seuil, exclus = reglages.get("seuil_pertinence", 40), reglages.get("mots_exclus", "")
        gardees = [o for o in offres if not pertinence.ecartee(o, seuil, exclus)]
        nouvelles = [o for o in gardees if o.cle not in deja]  # déjà triées par score ; écartées : pas d'alerte
        resume["retenues"] = len(gardees)
        resume["ecartees"] = len(offres) - len(gardees)
        resume["nouvelles"] = [{"cle": o.cle, "titre": o.titre, "entreprise": o.entreprise,
                                "score": int(o.score)} for o in nouvelles]
    except Exception as e:  # noqa: BLE001 - tout est consigné, rien ne doit planter en arrière-plan
        resume["erreur"] = str(e) or e.__class__.__name__
    _ecrire(resume, lignes_journal)
    return resume


def _ecrire(resume: dict, lignes: list[str]) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    fichier_resume().write_text(json.dumps(resume, ensure_ascii=False, indent=2), encoding="utf-8")
    bilan = f"ERREUR : {resume['erreur']}" if resume["erreur"] else \
        f"{resume['retenues']} offres retenues, {len(resume['nouvelles'])} nouvelles"
    texte = f"\n=== {resume['date']} - {bilan}\n" + "".join(f"  {l}\n" for l in lignes)
    journal = fichier_journal()
    ancien = journal.read_text(encoding="utf-8") if journal.exists() else ""
    journal.write_text((ancien + texte)[-100_000:], encoding="utf-8")  # garde la fin du journal


def dernier_resume() -> dict | None:
    try:
        return json.loads(fichier_resume().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def texte_resume(r: dict | None) -> str:
    if not r:
        return "La recherche automatique n'a pas encore tourné."
    quand = datetime.fromisoformat(r["date"]).strftime("le %d/%m/%Y à %H:%M")
    if r.get("erreur"):
        return f"Dernière recherche automatique {quand} : échec ({r['erreur']})."
    ecartees = r.get("ecartees", 0)
    return (f"Dernière recherche automatique {quand} : {r['retenues']} offres retenues, "
            f"{len(r['nouvelles'])} nouvelle(s)" + (f", {ecartees} écartée(s) (peu pertinentes)." if ecartees else "."))


# ------------------------------------------------------------- planification
def commande() -> tuple[str, str, str]:
    """(programme, arguments, dossier de travail) que la tâche planifiée doit lancer."""
    args = ["--auto"]
    if os.environ.get("RECHERCHE_EMPLOI_DIR"):
        args += ["--dossier", str(config.DATA_DIR)]
    if getattr(sys, "frozen", False):  # .exe PyInstaller
        prog, dossier = sys.executable, str(Path(sys.executable).parent)
    else:
        exe = Path(sys.executable)
        sans_console = exe.with_name("pythonw.exe")
        prog = str(sans_console if sans_console.exists() else exe)
        lanceur = Path(__file__).resolve().parent.parent / "lancer.py"
        args.insert(0, str(lanceur))
        dossier = str(lanceur.parent)
    return prog, " ".join(f'"{a}"' if " " in a else a for a in args), dossier


def xml_tache(heure: str) -> str:
    """Définition de la tâche : chaque jour à `heure`, rattrapée au démarrage si le PC était éteint."""
    h, m = verifier_heure(heure)
    prog, args, dossier = commande()
    debut = f"{datetime.now():%Y-%m-%d}T{h:02d}:{m:02d}:00"
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Recherche quotidienne des nouvelles offres d'emploi</Description></RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{debut}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <ExecutionTimeLimit>PT1H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(prog)}</Command>
      <Arguments>{escape(args)}</Arguments>
      <WorkingDirectory>{escape(dossier)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def verifier_heure(heure: str) -> tuple[int, int]:
    try:
        h, m = (int(x) for x in heure.strip().replace("h", ":").split(":"))
        if 0 <= h < 24 and 0 <= m < 60:
            return h, m
    except ValueError:
        pass
    raise ValueError("L'heure doit être au format HH:MM, par exemple 08:30.")


def _schtasks(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *args], capture_output=True, text=True,
                          encoding="oem", errors="replace", creationflags=_SANS_CONSOLE)


def planifier(heure: str) -> None:
    xml = xml_tache(heure)
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "tache.xml"
        f.write_text(xml, encoding="utf-16")
        r = _schtasks("/Create", "/TN", NOM_TACHE, "/XML", str(f), "/F")
    if r.returncode != 0:
        raise RuntimeError("Windows a refusé de créer la tâche planifiée : " + (r.stderr or r.stdout).strip())


def deplanifier() -> None:
    if est_planifiee():
        r = _schtasks("/Delete", "/TN", NOM_TACHE, "/F")
        if r.returncode != 0:
            raise RuntimeError("Impossible de supprimer la tâche planifiée : " + (r.stderr or r.stdout).strip())


def est_planifiee() -> bool:
    try:
        return _schtasks("/Query", "/TN", NOM_TACHE).returncode == 0
    except OSError:
        return False


# -------------------------------------------------------------- notification
def notifier(resume: dict) -> bool:
    """Petite fenêtre « N nouvelles offres ». Renvoie True si l'utilisateur veut ouvrir le programme."""
    import tkinter as tk
    from tkinter import ttk

    nouvelles = resume["nouvelles"]
    choix = {"ouvrir": False}
    w = tk.Tk()
    w.title("Recherche Emploi")
    w.attributes("-topmost", True)
    w.resizable(False, False)
    c = ttk.Frame(w, padding=14)
    c.pack()
    ttk.Label(c, text=f"🔔 {len(nouvelles)} nouvelle(s) offre(s) ce matin", font=("Segoe UI", 12, "bold")).pack(anchor="w")
    for n in nouvelles[:6]:
        ttk.Label(c, text=f"• {n['titre']} - {n['entreprise'] or '?'}  ({n['score']}/100)").pack(anchor="w")
    if len(nouvelles) > 6:
        ttk.Label(c, text=f"… et {len(nouvelles) - 6} autre(s)", foreground="#555").pack(anchor="w")
    b = ttk.Frame(c)
    b.pack(fill="x", pady=(10, 0))

    def ouvrir():
        choix["ouvrir"] = True
        w.destroy()

    ttk.Button(b, text="Voir les offres", command=ouvrir).pack(side="right")
    ttk.Button(b, text="Plus tard", command=w.destroy).pack(side="right", padx=6)
    w.update_idletasks()  # en bas à droite, comme une notification Windows
    x = w.winfo_screenwidth() - w.winfo_reqwidth() - 24
    y = w.winfo_screenheight() - w.winfo_reqheight() - 80
    w.geometry(f"+{x}+{y}")
    w.mainloop()
    return choix["ouvrir"]
