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
- ouvrir la même recherche **sans compte** sur Indeed, HelloWork, LinkedIn, Welcome to the Jungle et le site France Travail ;
- **filtrer** par distance, temps de trajet réel (voiture, transports en commun, vélo, à pied), type de contrat
  et salaire (*peu importe*, *au moins le SMIC*, *minimum* ou *tranche min - max*, par mois ou par an) ;
- donner un **score de pertinence** CV / offre (0 à 100) ;
- **exporter en Excel** (tableau filtrable, liens cliquables) ;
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
- Pour que les offres arrivent **dans la liste du programme** (avec score, temps de trajet, recherche du matin),
  il faut une **clé Adzuna** : ce n'est pas un compte de candidat, seulement un code gratuit qui identifie le
  programme auprès du service d'offres. Chaque personne crée la sienne (2 minutes, une seule fois) ;
  les clés ne sont jamais publiées sur GitHub.

## Clé Adzuna : une par personne

Les offres arrivent dans le programme grâce à **Adzuna** (gratuit, ouvert aux particuliers) :

1. Dans **Paramètres → Sources d'offres**, cliquez sur **« Comment obtenir ma clé Adzuna ? »** et suivez les étapes
   (inscription sur developer.adzuna.com, choisir *Personal job search*).
2. Collez l'*App ID* et l'*App Key*, cliquez sur **« Tester ma clé Adzuna »**, puis **Enregistrer les paramètres**.

Le quota gratuit est d'environ **250 appels par jour et 2 500 par mois, par personne** (le chiffre exact est
sur votre compte Adzuna). Le programme compte chaque appel, n'en fait jamais plus de 20 par minute et s'arrête
avant la limite : une recherche en utilise 5 à 10, la recherche du matin (seulement les offres des 3 derniers
jours) environ 5. Le quota restant s'affiche sous « Lancer la recherche ».
**Ne partagez pas votre clé** : chaque personne qui utilise le programme crée la sienne, et a donc son propre quota.

## Clés gratuites à créer

| Service | Pourquoi | Où |
|---|---|---|
| **Adzuna** (conseillé, ouvert aux particuliers) | Offres de nombreux sites d'emploi et d'entreprises en France | https://developer.adzuna.com/signup → inscription gratuite, l'*App ID* et l'*App Key* sont donnés tout de suite. |
| **France Travail** (organismes seulement) | Offres France Travail | Depuis fin 2026, l'API « Offres d'emploi » n'est plus en libre-service et **n'est pas accessible aux particuliers** (formulaire réservé aux entreprises, associations et administrations, avec SIRET). Si vous en avez une, collez l'*identifiant client* et la *clé secrète*. Sinon, utilisez Adzuna et le bouton « France Travail » de *Chercher aussi sur*. |
| **Navitia** (facultatif) | Temps de trajet exacts en transports en commun | https://navitia.io/inscription. Sans clé, le temps est estimé (affiché avec `~`). |
| **Anthropic** (facultatif, payant) | Lettre de motivation rédigée par l'IA pour chaque offre | https://console.anthropic.com → *Billing* (ajouter quelques euros de crédit) puis *API Keys* → *Create Key*. Quelques centimes par lettre. |
| **Gmail : mot de passe d'application** | Envoyer les candidatures | Activer la validation en 2 étapes, puis https://myaccount.google.com/apppasswords. **Ne jamais mettre le vrai mot de passe Gmail.** |

Tout se colle dans l'onglet **Paramètres**.

## Recherche automatique chaque matin

Dans **Paramètres → Recherche automatique chaque jour**, choisir l'heure puis cliquer sur *Activer*.
Windows lance alors la recherche tout seul (tâche planifiée « RechercheEmploi - recherche du matin »),
avec les derniers critères de l'onglet *Recherche*. Si le PC est éteint à cette heure-là, la recherche se fait
au démarrage suivant. Une petite fenêtre s'affiche en bas à droite **seulement s'il y a de nouvelles offres** ;
elles apparaissent en **gras** dans la liste de l'onglet *Recherche*. En cas de problème (pas d'Internet, clé expirée…),
le bouton *Voir le journal* explique ce qui s'est passé.

Si vous déplacez le dossier du programme ou passez au `.exe`, cliquez de nouveau sur *Activer*.

## Où sont mes données ?

Dans `Documents\RechercheEmploi\` : `reglages.json` (paramètres, clés), `offres.sqlite` (offres et suivi),
`lettres\` (lettres générées), `recherche_auto.log` (journal de la recherche automatique). Ce dossier contient vos clés : ne le partagez pas.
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
  recherche.py                enchaîne sources -> doublons -> filtres -> trajets -> score
  sources/francetravail.py    API France Travail (OAuth2 + recherche + test d'existence)
  sources/adzuna.py           API Adzuna
  sources/linkedin.py         lecture des alertes e-mail et des liens collés
  geo.py                      géocodage (Base Adresse Nationale) + temps de trajet (OSRM / Navitia)
  cv.py                       lecture du CV (PDF/Word) + score TF-IDF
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
