"""Point d'entrée : `python lancer.py` (ou F5 dans VS Code).

`lancer.py --auto [--dossier CHEMIN]` : recherche sans fenêtre, lancée chaque jour par la tâche planifiée ;
une petite fenêtre n'apparaît que s'il y a de nouvelles offres.
"""
import os
import sys


def _argument(nom):
    if nom in sys.argv:
        i = sys.argv.index(nom)
        return sys.argv[i + 1] if i + 1 < len(sys.argv) else ""
    return None


if __name__ == "__main__":
    dossier = _argument("--dossier")
    if dossier:  # avant tout import : config lit cette variable au chargement
        os.environ["RECHERCHE_EMPLOI_DIR"] = dossier
    from rechercheemploi.theme import nettete_windows
    nettete_windows()
    if "--auto" in sys.argv:
        from rechercheemploi import automatique
        resume = automatique.executer()
        if resume["nouvelles"] and automatique.notifier(resume):
            from rechercheemploi.interface import main
            main()
    else:
        from rechercheemploi.interface import main
        main()
