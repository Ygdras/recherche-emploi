# Consignes pour Claude (projet Recherche Emploi)

- Programme Windows en Python 3.11+, interface tkinter/ttk, **tout le texte visible en français**.
- Utilisateur non développeur : messages d'erreur clairs, jamais de trace Python affichée.
- Lancer : `python lancer.py` (`--auto` = recherche sans fenêtre, utilisée par la tâche planifiée). Tests : `python -m pytest` (aucun appel réseau dans les tests).
- Exe : `construire_exe.bat` (PyInstaller, `--onefile --windowed`). Ajouter tout nouveau fichier de données
  avec `--add-data`.
- Les travaux longs (réseau) passent par `App._tache()` pour ne pas figer la fenêtre ; ne jamais toucher aux
  widgets depuis un thread, utiliser `self.log()` / `self.q`.
- Format commun des offres : `models.Offre`. Une nouvelle source = un module dans `sources/` qui renvoie
  des `Offre`, appelé dans `recherche.lancer()`.
- Salaires stockés en **brut annuel** (`salaire_min`/`salaire_max`), affichés en brut mensuel.
- Règles à respecter :
  - aucun envoi d'e-mail sans la fenêtre de confirmation (`candidature.envoyer` n'est appelé qu'après
    `askyesno`) ;
  - pas de scraping de LinkedIn ni de contournement de protections anti-robots/CAPTCHA (conditions
    d'utilisation, risque de bannissement) : seulement API officielles, alertes e-mail, liens collés ;
  - la lettre par l'IA (`redaction_ia.py`) reste facultative et n'est qu'un brouillon dans la fenêtre de
    candidature : elle ne déclenche jamais d'envoi ;
  - Adzuna : chaque appel passe par `adzuna.Quota` (jamais de dépassement, 20 appels/min au plus) ; chaque
    utilisateur a sa propre clé, jamais de clé dans le code ;
  - rythme raisonnable des requêtes (voir `verification.py`, `geo.py`).
- Ne jamais committer `reglages.json`, `offres.sqlite` ni des clés.
