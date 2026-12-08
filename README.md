# Agenda tournois volley

L'application lit chaque jour les calendriers FFvolley et les tournois d'Accrootournois,
puis publie une page web.

## Installation (une seule fois)
1. Créer un compte sur github.com, puis un dépôt **public** (par exemple `agenda-volley`).
2. "Add file > Upload files" : envoyer `app.py`, `config.json` et `README.md`.
3. "Settings > Pages > Source" : choisir **GitHub Actions**.
4. "Add file > Create new file" : nommer le fichier `.github/workflows/update.yml`
   et y coller le contenu du fichier du même nom. Valider.
5. Onglet "Actions" : attendre la coche verte. L'adresse de la page s'affiche dans l'exécution.

## Au quotidien
- Ajouter un ami : une ligne dans `joueurs` (config.json). `equipe` = nom exact sur le site FFvolley.
- Indisponibilités : `"Nina": ["2027-02-13", "2027-02-20/2027-02-28"]`
- Entraînements réguliers : dans `entrainements` (config.json), par exemple
  `{"prenoms": ["Nina", "Théodore"], "jour": "vendredi"}`. Ces jours-là, les joueurs sont marqués
  « entraînement » (donc pas libres), sauf pendant les vacances scolaires de `zone_vacances`
  (calendrier officiel de l'Éducation nationale).
- Chaque nouvelle saison : mettre à jour `saison`, `poule`, `entite`, `equipe`.
- En cas d'échec, l'ancienne page reste en ligne (voir l'onglet "Actions" ; vérifier la date affichée).

## Saisie des indisponibilités depuis la page (feuille Google)
Sur la page, chacun peut cliquer sur son prénom un jour donné pour se déclarer indisponible
(ou de nouveau libre). Les saisies sont enregistrées dans une feuille Google.
Les matchs et les indisponibilités de `config.json` ne se modifient pas depuis la page.

Mise en place (une seule fois) :
1. Sur drive.google.com, créer une feuille Google (nom au choix, par exemple « Agenda volley »).
2. Dans la feuille : "Extensions > Apps Script". Effacer le contenu, coller celui du fichier
   `indisponibilites.gs`, puis enregistrer (icône disquette).
3. "Déployer > Nouveau déploiement" ; type : **Application Web** ;
   "Exécuter en tant que" : **Moi** ; "Qui a accès" : **Tout le monde**. Cliquer "Déployer"
   et autoriser l'accès (Google affiche un avertissement : "Paramètres avancés > Accéder à…").
4. Copier l'URL de l'application Web (elle se termine par `/exec`) et la coller dans
   `config.json`, champ `url_indisponibilites`.

Les saisies sont dans l'onglet « Indisponibilites » de la feuille : on peut les corriger à la main.

Tournois complets : quand la page d'inscription d'un tournoi indique qu'il n'y a plus de place,
cliquer sur « Signaler complet » à côté du tournoi. Il apparaît alors barré avec l'étiquette
« Complet » pour tout le monde, et la case « Masquer les tournois complets » permet de ne plus le voir.
Un nouveau clic (« Plus complet ? ») annule le signalement. Les signalements sont dans l'onglet
« Complets » de la feuille.

Temps de trajet : en haut de la page, saisir son adresse de départ, choisir voiture ou transports,
puis cliquer sur « Temps de trajet ». Chaque tournoi affiché indique alors la durée (calculée par Google Maps
via le script de la feuille, gratuitement, dans la limite d'environ 1 000 calculs par jour) et un lien
« Itinéraire ». L'adresse reste sur l'appareil de chacun : elle n'est pas enregistrée dans la feuille.
La case « Trier par temps de trajet » classe les tournois de chaque jour du plus proche au plus loin.

Mettre à jour le script (quand `indisponibilites.gs` change) : dans Apps Script, remplacer le code
par le nouveau contenu et enregistrer, puis "Déployer > Gérer les déploiements", icône crayon,
"Version : Nouvelle version", "Déployer". L'URL `/exec` reste la même.
Sans URL dans `config.json`, la page fonctionne comme avant, sans saisie.

## À savoir
La page et le dépôt sont publics : prénoms, équipes et indisponibilités sont visibles.
Toute personne qui a l'adresse de la page peut modifier les indisponibilités saisies, pour n'importe qui.
