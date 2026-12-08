# Agenda tournois volley

L'application lit chaque jour les calendriers FFvolley et les tournois d'Accrootournois,
puis publie une page web.

## Installation (une seule fois)
1. Créer un compte sur github.com, puis un dépôt **public** (par exemple `agenda-volley`).
2. "Add file > Upload files" : envoyer `app.py`, `config.json` et `LISEZMOI.md`.
3. "Settings > Pages > Source" : choisir **GitHub Actions**.
4. "Add file > Create new file" : nommer le fichier `.github/workflows/update.yml`
   et y coller le contenu du fichier du même nom. Valider.
5. Onglet "Actions" : attendre la coche verte. L'adresse de la page s'affiche dans l'exécution.

## Au quotidien
- Ajouter un ami : une ligne dans `joueurs` (config.json). `equipe` = nom exact sur le site FFvolley.
- Indisponibilités : `"Nina": ["2027-02-13", "2027-02-20/2027-02-28"]`
- Chaque nouvelle saison : mettre à jour `saison`, `poule`, `entite`, `equipe`.
- En cas d'échec, l'ancienne page reste en ligne (voir l'onglet "Actions" ; vérifier la date affichée).

## À savoir
La page et le dépôt sont publics : prénoms, équipes et indisponibilités sont visibles.
