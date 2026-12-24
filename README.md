# Recherche Emploi

Programme Windows gratuit, en français, pour chercher un emploi et suivre ses candidatures.

```
┌ Ce que je cherche ─┐┌ Offres ─────────────────────────────┐┌ Résumé de l'offre ──┐
│ métiers, distance, ││ Score  Titre          Entreprise  … ││ Agent d'accueil      │
│ trajet, salaire,   ││  81    Agent d'accueil Mairie       ││ Entreprise, lieu,    │
│ contrats           ││  64    Assistant adm.  Transports…  ││ trajet, salaire,     │
│ 📎 Mon CV          ││                                     ││ score, description…  │
│ [Lancer la         ││                                     ││                      │
│  recherche]        ││                                     ││ [Ouvrir] [Postuler…] │
│ Chercher aussi sur ││                                     ││                      │
│ Indeed, LinkedIn…  ││                                     ││                      │
└────────────────────┘└─────────────────────────────────────┘└──────────────────────┘
```

Il permet de :

- **chercher des offres** sur Adzuna (et France Travail pour les organismes qui ont accès à son API) à partir de mots-clés et du CV ;
- chercher **en même temps et sans clé** sur Choisir le service public (mairies, hôpitaux, État) et Meteojob ;
- lire **sans clé** les offres publiées par des entreprises sur leur propre site : **Lidl, Monoprix, Veolia** ;
- lire **sans clé** une partie des offres du site France Travail (option à cocher) ;
- **surveiller sans clé** les pages d'offres de votre choix (bot) ;
- ouvrir la même recherche **sans compte** sur Indeed, HelloWork, LinkedIn, Welcome to the Jungle et le site France Travail ;
- **filtrer** par distance, temps de trajet réel (voiture, transports en commun, vélo, à pied), type de contrat
  et salaire (*peu importe*, *au moins le SMIC*, *minimum* ou *tranche min - max*, par mois ou par an) ;
- donner un **score de pertinence** CV / offre (0 à 100), expliqué, et **masquer les offres sans rapport** avec le CV ;
- voir le **trajet sur une carte**, avec les numéros de bus, métro, RER et tram, et l'ouvrir dans Google Maps ;
- **classer** la liste en cliquant sur une colonne, **filtrer par score** (couleur du rouge au vert foncé), **masquer**
  une offre sans la perdre ;
- garder des **favoris ★**, choisir les **colonnes** affichées, passer en **mode sombre** ;
- **fusionner les doublons** (la même offre vue sur plusieurs sites), en gardant la version la plus complète ;
- **exporter en Excel** (tableau filtrable, colonnes *Score* et *Pourquoi*, liens cliquables) ;
- **vérifier si les offres existent toujours** ;
- préparer une **lettre de motivation** (modèle, ou rédigée par l'IA Claude si vous avez une clé) et **envoyer le CV par e-mail, uniquement après validation** ;
- lancer la **recherche automatiquement chaque matin** et prévenir des **nouvelles offres** ;
- **suivre les candidatures** (envoyée, relance, entretien, refus) avec rappel des relances ;
- importer les **offres LinkedIn** depuis les alertes e-mail ou des liens collés (sans robot).

## Installation (une seule fois)

0. Télécharger le programme : sur la page GitHub, bouton vert **Code → Download ZIP**, puis extraire le dossier
   (ou `git clone` si vous connaissez Git).
1. Installer **Python 3.11 ou plus** : https://www.python.org/downloads/ (cocher *Add python.exe to PATH*).
2. Double-cliquer sur **`installer.bat`**.
3. Lancer avec **`lancer.bat`**, ou ouvrir le dossier dans VS Code et appuyer sur **F5**.
   Après une mise à jour du programme, relancez `installer.bat` une fois (nouvelles bibliothèques).
4. Pour un `.exe` : double-cliquer sur **`construire_exe.bat`**, le fichier est créé dans `dist\RechercheEmploi.exe`.

## Chercher sans compte

Aucun compte n'est nécessaire pour chercher : vous ne vous connectez jamais à LinkedIn, Indeed, etc.
Un compte ou une adresse e-mail ne sert qu'**au moment de postuler**.

- Les boutons **« Chercher aussi sur (sans compte) »** ouvrent la recherche toute prête (métier + ville) dans votre
  navigateur. Rien n'est installé ni demandé.
- Pour recevoir **plus d'offres dans la liste du programme** (avec score, temps de trajet, recherche du matin),
  ajoutez une **clé Adzuna** : ce n'est pas un compte de candidat, seulement un code gratuit qui identifie le
  programme auprès du service d'offres. Chaque personne crée la sienne (2 minutes, une seule fois) ;
  les clés ne sont jamais publiées sur GitHub.

## Sites lus sans clé

**Choisir le service public** et **Meteojob** autorisent la lecture automatique de leurs offres : ils sont activés
d'office (à décocher dans *Paramètres → Sites d'offres*). Toutes les sources sont lues en même temps ; avec les
pauses de politesse, comptez 1 à 2 minutes. Une source en panne n'arrête pas les autres.

- 15 pages au plus par site et par recherche. Les fiches du service public sont gardées 15 jours : relancer la recherche
  en ouvre de nouvelles.
- Poste public permanent : affiché « CDI », avec le détail (« ouvert aux titulaires et aux contractuels »).
- Les offres restent sur votre PC, pour votre usage personnel.
- HelloWork, Indeed, LinkedIn et Welcome to the Jungle refusent les robots. Cochez **« Les ouvrir aussi à chaque
  recherche »** pour que leur page de résultats s'ouvre dans votre navigateur.

### Sites d'entreprises

**Lidl**, **Monoprix** et **Veolia** laissent les robots lire leurs offres. Le programme n'ouvre que celles qui sont dans
votre rayon et en rapport avec vos mots-clés (15 pages au plus par site, 10 pour Monoprix qui demande 10 secondes entre
deux pages). Une annonce plus ancienne mais encore en ligne et mise à jour récemment est gardée, jusqu'à 6 mois après sa
publication. À décocher dans *Paramètres → Sites d'offres*.

Vérifiés en décembre 2026 et **non ajoutés** : SNCF, Société Générale et Orange (leurs conditions interdisent de copier
les offres), Carrefour, BNP Paribas et Safran (refusent les robots), SmartRecruiters (robots.txt), L'Oréal
(conditions impossibles à lire), AP-HP (le site ne donne au robot que ses 20 premières offres).

## Carte, score et classement

- Choisissez une offre : la **carte** montre le trajet, et les pastilles en dessous les lignes à prendre (« Métro 5 › Bus
  234 »). Passez la souris sur une pastille pour voir les arrêts. Molette : zoom ; cliquer-glisser : déplacer.
  Le trajet est calculé pour un départ un jour de semaine à 8 h.
- Beaucoup d'annonces ne donnent que la commune : le trajet va alors jusqu'à son centre.
- `~25` : durée estimée ; `25` : durée réelle, connue dès que vous avez affiché l'offre.
- En-têtes : `⇅` colonne à cliquer pour classer, `▲` `▼` classement en cours. Un second clic inverse l'ordre.
- Les deux poignées de la barre colorée gardent les scores entre deux valeurs.
- **Masquer** grise l'offre et la range en bas de la liste ; **Réafficher** la remet à sa place.
- **Vie privée** : la position de votre adresse et celle de l'offre sont envoyées à
  [Transitous](https://transitous.org) (transports en commun, service libre tenu par des bénévoles) ou à OSRM (voiture,
  vélo, à pied). Le fond de carte vient d'[OpenStreetMap](https://www.openstreetmap.org/copyright), qui voit la zone
  affichée. Ni nom ni CV ne sont envoyés.

## Clé Adzuna : une par personne

Les offres arrivent dans le programme grâce à **Adzuna** (gratuit, ouvert aux particuliers) :

1. Dans **Paramètres → Sites d'offres**, cliquez sur **« Comment obtenir ma clé Adzuna ? »** et suivez les étapes
   (inscription sur developer.adzuna.com, choisir *Personal job search*).
2. Collez l'*App ID* et l'*App Key*, cliquez sur **« Tester ma clé Adzuna »**, puis **Enregistrer les paramètres**.

Le quota gratuit est d'environ **250 appels par jour et 2 500 par mois, par personne** (le chiffre exact est
sur votre compte Adzuna). Le programme compte chaque appel, n'en fait jamais plus de 20 par minute et s'arrête
avant la limite : une recherche en utilise 5 à 10, la recherche du matin (seulement les offres des 3 derniers
jours) environ 5. Le quota restant s'affiche sous « Lancer la recherche ».
**Ne partagez pas votre clé** : chaque personne qui utilise le programme crée la sienne, et a donc son propre quota.

## France Travail sans clé (site public)

Dans **Paramètres → Sites d'offres**, partie *France Travail (site public, sans clé)*, cochez la case puis **Enregistrer les paramètres**.
L'option est désactivée par défaut, et ignorée si vous avez une clé API France Travail.

- France Travail interdit aux robots la recherche par mots-clés. Le programme lit donc les **pages métier** que le
  site leur ouvre (« secrétaire » en Seine-Saint-Denis, par exemple), pour votre département puis ses voisins dans
  votre rayon. Le journal indique la page choisie pour chaque mot-clé, et les mots-clés sans page.
- Limites : 20 offres par métier et par département, 15 pages et 200 offres par recherche (environ une minute).
  Ces 20 offres sont choisies par le site : les plus récentes peuvent manquer, surtout dans la recherche du matin.
- Seul un **extrait** est lisible, sans salaire ni contact : cliquez sur « Ouvrir l'offre » pour le reste.
  Si vous filtrez par salaire, gardez les offres sans salaire indiqué, sinon elles seront toutes écartées.
- Les pages lues sont gardées 6 heures sur votre PC. Si le site refuse, le programme s'arrête et le dit.

## Pertinence : ne garder que les offres en lien avec le CV

- Le programme lit votre CV : métiers déjà occupés, compétences, outils (Excel, Sage…), diplômes et langues.
  Le score (0 à 100) compte surtout l'**intitulé du poste** (proche de votre recherche ou de vos anciens postes),
  puis les compétences demandées par l'offre que vous avez. Le résumé de l'offre dit **pourquoi**, et ce qui manque.
- Sans mots-clés, le bouton « Lancer la recherche » propose les métiers de votre CV, modifiables.
- **Mots à exclure du titre** (colonne de gauche) : par exemple `commercial; nuit`.
- **Paramètres → Pertinence** : curseur *Pertinence minimale* (40 par défaut). Les offres en dessous sont
  **masquées, pas supprimées** : le lien « X offres écartées (voir) » au-dessus de la liste les affiche en gris.
  Après avoir changé de CV, cliquez sur *Recalculer les scores*.
- Synonymes et compétences : le programme connaît les métiers courants, au féminin comme au masculin
  (« hôtesse d'accueil » = « agent d'accueil »). Pour en ajouter, cliquez sur « mon dictionnaire » dans la même section.
- **Avis de l'IA (facultatif, payant)** : avec une clé Anthropic, les offres **proches du minimum** sont soumises à
  l'IA, qui dit si elles correspondent et pourquoi (affiché dans le résumé). 2 appels de 10 offres au plus par
  recherche (réglable), soit quelques centimes ; le coût estimé est écrit dans le journal. Un avis n'est demandé
  qu'une fois par offre. Le CV et ces offres sont alors envoyés à Anthropic.

## Bot : surveiller des pages sans clé

Dans **Paramètres → Sites d'offres**, partie *Bot*, collez une adresse par ligne (page « Recrutement » d'une
entreprise, d'une mairie, d'un hôpital…), puis **Enregistrer les paramètres**. Le bot est alors utilisé à chaque
recherche, seul ou en plus d'Adzuna.

- Il ne lit que les sites qui publient leurs offres au format `JobPosting` (celui de Google) ; le journal signale
  les pages sans annonce lisible.
- Il ouvre 30 pages au maximum par recherche, avec 3 secondes de pause, et ne passe pas aux pages de résultats suivantes.
- Il respecte `robots.txt` et s'arrête si le site refuse. Vérifiez aussi les conditions d'utilisation du site.
- LinkedIn est exclu : utilisez les alertes e-mail.

## Clés gratuites à créer

| Service | Pourquoi | Où |
|---|---|---|
| **Adzuna** (conseillé, ouvert aux particuliers) | Offres de nombreux sites d'emploi et d'entreprises en France | https://developer.adzuna.com/signup → inscription gratuite, l'*App ID* et l'*App Key* sont donnés tout de suite. |
| **France Travail** (organismes seulement) | Offres France Travail | Depuis fin 2026, l'API « Offres d'emploi » n'est plus en libre-service et **n'est pas accessible aux particuliers** (formulaire réservé aux entreprises, associations et administrations, avec SIRET). Si vous en avez une, collez l'*identifiant client* et la *clé secrète*. Sinon, cochez l'option *site public* (sans clé), utilisez Adzuna et le bouton « France Travail » de *Chercher aussi sur*. |
| **Navitia** (facultatif) | Temps de trajet exacts en transports en commun | https://navitia.io/inscription. Sans clé, le temps est estimé (affiché avec `~`). |
| **Anthropic** (facultatif, payant) | Lettre de motivation rédigée par l'IA pour chaque offre, avis sur les offres proches du seuil de pertinence | https://console.anthropic.com → *Billing* (ajouter quelques euros de crédit) puis *API Keys* → *Create Key*. Quelques centimes par lettre. |
| **Gmail : mot de passe d'application** | Envoyer les candidatures | Activer la validation en 2 étapes, puis https://myaccount.google.com/apppasswords. **Ne jamais mettre le vrai mot de passe Gmail.** |

Tout se colle dans l'onglet **Paramètres**.

## Raccourcis

| Touche | Effet |
|---|---|
| F5 | lancer la recherche |
| Ctrl + F | filtrer la liste |
| Entrée | ouvrir l'offre sur son site |
| F | ajouter aux favoris ou retirer |
| Suppr, puis Ctrl + Z | masquer l'offre, annuler |
| Clic droit | toutes les actions sur une offre ; sur les titres de colonnes : choisir les colonnes |

Les critères moins courants (trajet, transport, salaire, mots exclus) sont sous **▸ Plus de critères** ; ceux qui sont
actifs restent résumés juste en dessous. Un favori reste toujours visible, même sous la pertinence minimale.

## Recherche automatique chaque matin

Dans **Paramètres → Recherche automatique**, choisir l'heure puis cliquer sur *Activer*.
Windows lance alors la recherche tout seul (tâche planifiée « RechercheEmploi - recherche du matin »),
avec les derniers critères de l'onglet *Recherche*. Si le PC est éteint à cette heure-là, la recherche se fait
au démarrage suivant. Une petite fenêtre s'affiche en bas à droite **seulement s'il y a de nouvelles offres au-dessus
de la pertinence minimale** (les autres sont enregistrées mais masquées) ;
elles apparaissent en **gras** dans la liste de l'onglet *Recherche*. En cas de problème (pas d'Internet, clé expirée…),
le bouton *Voir le journal* explique ce qui s'est passé.

Si vous déplacez le dossier du programme ou passez au `.exe`, cliquez de nouveau sur *Activer*.

## Où sont mes données ?

Dans `Documents\RechercheEmploi\` : `reglages.json` (paramètres, clés), `offres.sqlite` (offres et suivi),
`lettres\` (lettres générées), `recherche_auto.log` (journal de la recherche automatique), `cache_francetravail.sqlite`, `cache.sqlite` et `tuiles\` (pages, trajets et cartes déjà lus, peuvent être supprimés), `mon_dictionnaire.json` (vos synonymes). Ce dossier contient vos clés : ne le partagez pas.
Au premier lancement, le profil peut être pré-rempli : copiez `rechercheemploi/profil_initial.exemple.json` en
`rechercheemploi/profil_initial.json` et remplissez-le (ce fichier reste sur votre PC, il n'est pas publié).

En développement (F5 « Lancer Recherche Emploi »), les données vont dans `donnees_test\` pour ne pas
toucher aux vraies.

## Pourquoi pas de robot LinkedIn ?

LinkedIn interdit l'extraction automatisée et bannit les comptes qui la pratiquent (même avec des
techniques « anti-détection »). Le programme récupère donc les offres LinkedIn **sans se connecter** :
alertes e-mail LinkedIn enregistrées en `.eml`, ou liens collés dans l'onglet *LinkedIn et autres sites*.
La vérification « toujours en ligne » se fait au rythme d'une page toutes les 2 à 3 secondes.

## Organisation du code

```
lancer.py                     point d'entrée
rechercheemploi/
  interface.py                fenêtre (tkinter) : écran Recherche en 3 colonnes, Suivi, LinkedIn, Paramètres
  liens.py                    recherches toutes prêtes sur les sites d'emploi (ouvertes dans le navigateur)
  recherche.py                enchaîne sources -> doublons (fusion entre sources) -> filtres -> trajets -> score
  sources/francetravail.py    API France Travail (OAuth2 + recherche + test d'existence)
  sources/francetravail_site.py  pages métier publiques de France Travail (sans clé, robots.txt, cache)
  sources/adzuna.py           API Adzuna
  sources/bot.py              pages publiques choisies par l'utilisateur (robots.txt, JSON-LD JobPosting)
  sources/choisir_service_public.py  offres de la fonction publique (sans clé)
  sources/meteojob.py         offres Meteojob (sans clé)
  sources/entreprises.py      sites de recrutement de Lidl, Monoprix et Veolia (sans clé)
  sources/linkedin.py         lecture des alertes e-mail et des liens collés
  itineraire.py               trajet détaillé : lignes et tracé (Transitous / OSRM)
  carte.py                    carte OpenStreetMap dans la fenêtre
  theme.py                    mode clair ou sombre, netteté selon l'agrandissement de Windows
  couleurs.py, widgets.py     couleur du score ; filtre de score, bulle d'aide, page défilante, tri
  cache.py                    réponses déjà reçues (SQLite) et compteur d'appels par jour
  geo.py                      géocodage (Base Adresse Nationale) + temps de trajet (OSRM / Navitia)
  cv.py                       lecture du CV (PDF/Word)
  pertinence.py               profil du CV, score 0-100, mots exclus, offres écartées
  pertinence.json             dictionnaire des métiers (synonymes, féminin), compétences, outils, diplômes, langues
  reclassement_ia.py          avis de l'IA sur les offres proches du seuil (facultatif)
  salaire.py                  lecture des salaires en texte -> brut annuel
  config.py                   réglages par défaut, SMIC, fourchette de salaire
  stockage.py                 base SQLite des offres et du suivi
  excel.py                    export Excel
  verification.py             offres toujours en ligne ?
  automatique.py              recherche quotidienne : tâche planifiée Windows, mode sans fenêtre (lancer.py --auto)
  candidature.py              lettre de motivation, .docx, envoi SMTP
  redaction_ia.py             lettre rédigée par l'IA Claude (SDK anthropic, clé facultative)
tests/                        tests sans Internet : python -m pytest
```

## Idées pour la suite

- Autres sources officielles : API La Bonne Alternance, Welcome to the Jungle (flux partenaires).

## Licence

MIT (voir `LICENSE`). Itinéraires : [Transitous](https://transitous.org/sources/). Cartes : © les contributeurs
d'[OpenStreetMap](https://www.openstreetmap.org/copyright).
