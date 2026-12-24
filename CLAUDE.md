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
- Pertinence : `pertinence.py` (score **absolu** 0-100, l'intitulé pèse le plus) et `pertinence.json` (synonymes,
  compétences ; ajouts de l'utilisateur dans `DATA_DIR/mon_dictionnaire.json`). Une offre sous le seuil ou avec un
  mot exclu est **masquée, jamais supprimée** (`pertinence.ecartee`). Toute variante du dictionnaire doit passer
  `test_dictionnaire_bien_ecrit`.
- Doublons entre sources : `recherche.fusionner_doublons` (titre, entreprise et ville normalisés). La recherche du
  matin ne signale que les nouvelles offres non écartées.
- Sources interrogées en même temps (`recherche._sources`, un thread chacune) : une source ne doit toucher ni aux
  widgets ni à la base, et une panne n'arrête pas les autres.
- Une offre masquée à la main reste dans la liste, grisée et en bas (`arbre.en_bas`) ; ne jamais la retirer.
- Score : pastille image dans la colonne `#0` (`couleurs.pastille`), un Treeview ne sait pas colorer une seule case.
  Le tri utilise `arbre.valeurs` (valeurs brutes), pas le texte affiché.
- Apparence (`theme.py`) : jamais de couleur en dur dans `interface.py`, utiliser les styles `Discret`, `Lien`, `Alerte.TLabel`
  et l'attribut `role` des `tk.Text`/`Canvas` ; toute taille en pixels passe par `App._px()` ; ouvrir les fenêtres avec
  `App._fenetre()`. Vérifier les deux modes.
- Un critère replié (« Plus de critères ») doit apparaître dans `config.resume_criteres`.
- Un favori, une candidature ou une offre masquée à la main n'est jamais écarté (`App._raison`).
- La carte a son propre thread (`App._demander_trajet`), pour fonctionner pendant une recherche.
- Salaires stockés en **brut annuel** (`salaire_min`/`salaire_max`), affichés en brut mensuel.
- Règles à respecter :
  - aucun envoi d'e-mail sans la fenêtre de confirmation (`candidature.envoyer` n'est appelé qu'après
    `askyesno`) ;
  - pas de scraping de LinkedIn ni de contournement de protections anti-robots/CAPTCHA (conditions
    d'utilisation, risque de bannissement) : seulement API officielles, alertes e-mail, liens collés ;
  - exception voulue par l'utilisateur : `sources/bot.py` lit les pages publiques qu'il a lui-même indiquées
    (`bot_urls`). Il respecte robots.txt, fait une pause entre les pages, en ouvre un nombre limité et s'arrête au
    moindre refus (401, 403, 429, CAPTCHA). Jamais LinkedIn, jamais de connexion à un compte ;
  - exception voulue par l'utilisateur : `sources/francetravail_site.py` lit les pages « métier + département » du site
    public France Travail (option `ft_site`, désactivée par défaut, ignorée si une clé API est renseignée). Chaque
    adresse, redirections comprises, est vérifiée par `urllib.robotparser` **et** `bot.Robots` (le premier ignore les
    jokers). Jamais `motsCles=` ni `t:ac=` (interdits par robots.txt), jamais leur API interne ni de navigateur
    automatisé. User-Agent honnête, 3 s entre deux requêtes, `PAGES_MAX`/`OFFRES_MAX` par recherche, cache SQLite,
    arrêt au premier refus (401, 403, 429, CAPTCHA) sans contournement. Pas de données sur les recruteurs ;
  - `sources/choisir_service_public.py` et `sources/meteojob.py` (cochées par défaut, voulues par l'utilisateur) : sites dont
    robots.txt autorise la recherche. Navigation par `bot._Navigateur` (robots.txt, 3 s, 15 pages au plus par site,
    arrêt au premier refus). HelloWork, Welcome to the Jungle, Indeed et LinkedIn : seulement des onglets ouverts dans
    le navigateur (`liens.py`), jamais pendant la recherche du matin ;
  - `sources/entreprises.py` (Lidl, Monoprix, Veolia ; cochées par défaut, voulues par l'utilisateur) : mêmes règles, à
    partir du sitemap. N'ajouter une entreprise qu'après avoir lu son robots.txt **et** ses conditions d'utilisation
    (la SNCF, Société Générale et Orange l'interdisent alors que leur robots.txt l'autorise) ;
  - Transitous (`itineraire.py`) : un appel seulement pour l'offre affichée, jamais pour toute la liste ; cache,
    `APPELS_JOUR` (leur limite : 720), User-Agent avec le lien du dépôt, lien vers leurs sources, code sous licence libre ;
  - tuiles OpenStreetMap (`carte.py`) : mention visible, cache de 7 jours, 2 téléchargements à la fois, rien d'avance ;
  - la lettre par l'IA (`redaction_ia.py`) reste facultative et n'est qu'un brouillon dans la fenêtre de
    candidature : elle ne déclenche jamais d'envoi ;
  - l'avis de l'IA sur la pertinence (`reclassement_ia.py`) est facultatif : seulement avec une clé, seulement les
    offres proches du seuil, `ia_appels_max` appels au plus par recherche, coût estimé écrit dans le journal, avis
    déjà donnés réutilisés ;
  - Adzuna : chaque appel passe par `adzuna.Quota` (jamais de dépassement, 20 appels/min au plus) ; chaque
    utilisateur a sa propre clé, jamais de clé dans le code ;
  - rythme raisonnable des requêtes (voir `verification.py`, `geo.py`).
- Ne jamais committer `reglages.json`, `offres.sqlite` ni des clés.
