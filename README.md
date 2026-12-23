# Foody

Site Flask qui aide à manger selon son objectif : recherche parmi 334 000 recettes, calcul des
besoins en calories, semaine de repas, liste de courses et suivi du poids.

**[Essayer la démo en ligne](https://foody-b6r3.onrender.com)** : aucune inscription. Le site s'endort
sans visite, la première page peut donc mettre environ une minute à s'ouvrir.

![Page d'accueil](docs/accueil.jpg)

| Recherche | Semaine de repas | Suivi du poids |
|---|---|---|
| ![Recherche de recettes](docs/recettes.jpg) | ![Semaine de repas](docs/semaine.jpg) | ![Courbe de poids](docs/poids.jpg) |

## Fonctions

- **Recherche en français** dans des recettes en anglais, avec filtres (repas, calories, temps).
- **Programme** : besoins selon la formule de Mifflin-St Jeor, puis repas proches de l'objectif.
- **Recettes proches** par similarité cosinus sur les valeurs nutritionnelles et la catégorie.
- **Analyse d'ingrédients** : estime si un plat a des chances d'être sain. Quand elle tranche,
  l'estimation est juste dans environ 7 cas sur 10.
- **Espace personnel** : favoris, semaine, liste de courses, poids, export et suppression des données.
- **Mode démo** : un espace temporaire déjà rempli, sans inscription.

## Choix techniques

- **Index NumPy en mémoire** à la place des modèles scikit-learn chargés au démarrage : la mémoire
  passe d'environ 500 Mo à 100 Mo (mesuré sous Windows, un seul processus).
- **SQLite ou PostgreSQL** avec SQLAlchemy.
- **Sécurité** : mots de passe hachés avec scrypt, jetons CSRF, politique CSP stricte, blocage après
  10 échecs de connexion.
- **Tests automatiques** des calculs, des pages, des comptes et du mode démo.
- **Docker**, avec Caddy pour le HTTPS et une sauvegarde quotidienne.

## Lancer le site

Il faut Python 3.12 et [Git LFS](https://git-lfs.com).

```bash
git lfs pull --include "data/*"
python -m venv venv
venv\Scripts\activate            # Linux et macOS : source venv/bin/activate
pip install -r requirement.txt
python build_data.py             # crée la base de recettes, environ 30 secondes
```

Copiez `.env.example` vers `.env`, mettez-y une `SECRET_KEY` (et `DEMO_MODE=1` pour la démo), puis :

```bash
python app.py
python -m unittest discover -s tests
```

La mise en ligne est expliquée dans [DEPLOIEMENT.md](DEPLOIEMENT.md).

## Données

[Food.com Recipes and Reviews](https://www.kaggle.com/datasets/irkaal/foodcom-recipes-and-reviews),
publié sur Kaggle sous licence CC0. Les notebooks d'exploration sont dans `ipnbFiles/`.

Les résultats sont indicatifs et ne remplacent pas l'avis d'un médecin ou d'un diététicien.
