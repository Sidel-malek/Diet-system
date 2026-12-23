# Mettre Foody en ligne

Deux possibilités : une **démo gratuite** pour un portfolio, ou un **vrai site** avec des comptes.

# Démo pour un portfolio (Render, gratuit)

1. Révoquez l'ancienne clé Google : elle est dans l'historique Git, visible de tous.
2. Envoyez le code sur la branche `main` de GitHub.
3. Créez un compte sur https://render.com et reliez-le à GitHub.
4. Choisissez **New > Blueprint**, puis ce dépôt. Render lit `render.yaml` : rien à remplir.
5. Attendez la fin de la construction, puis ouvrez l'adresse en `.onrender.com`.

Le mode démo n'a ni inscription ni e-mail. Chaque visiteur reçoit un espace fictif, effacé au plus
tard au bout de 24 heures ou quand le site redémarre. Le site s'endort après 15 minutes sans
visite : la visite suivante attend environ une minute.

# Vrai site avec des comptes (serveur)

Tout tourne sur un seul serveur avec Docker : le site, HTTPS automatique (Caddy) et une
sauvegarde quotidienne des comptes.

## 1. Avant de commencer

- [ ] Révoquer l'ancienne clé Google dans Google Cloud Console : elle est dans l'historique Git.
- [ ] Rédiger les mentions légales et la politique de confidentialité (le site enregistre le poids).
- [ ] Louer un serveur (VPS) sous Ubuntu ou Debian : 2 Go de mémoire et 20 Go de disque.
- [ ] Acheter un nom de domaine et créer un enregistrement DNS `A` vers l'adresse IP du serveur.
- [ ] Obtenir un accès SMTP (chez votre fournisseur d'e-mails) pour « mot de passe oublié ».
      Sans lui, le site marche mais ne propose pas ce lien.

## 2. Préparer le serveur

Installez Docker en suivant https://docs.docker.com/engine/install/ puis :

```bash
sudo apt install git git-lfs
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable
```

## 3. Installer le site

Seul le CSV est nécessaire, pas les anciens modèles :

```bash
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/Sidel-malek/Diet-system.git foody
cd foody
git lfs pull --include "data/*"
cp .env.example .env
chmod 600 .env
openssl rand -hex 32
nano .env
```

Dans `.env`, remplissez :

- `SECRET_KEY` : la valeur affichée par `openssl` ;
- `DOMAIN` : votre domaine, par exemple `foody.fr` ;
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` : votre accès SMTP.

Laissez `DATABASE_URL`, `USERS_DATABASE_URL` et `SITE_URL` vides. Puis démarrez :

```bash
sudo docker compose up -d --build
```

La première fois prend plusieurs minutes. Ouvrez ensuite `https://votre-domaine`, créez un
compte et essayez « Mot de passe oublié ».

## 4. Au quotidien

| Besoin | Commande |
|---|---|
| État du site | `sudo docker compose ps` |
| Messages d'erreur | `sudo docker compose logs --tail 100 site` |
| Mettre à jour | `GIT_LFS_SKIP_SMUDGE=1 git pull`, `git lfs pull --include "data/*"`, puis `sudo docker compose up -d --build` |
| Sauvegarder maintenant | `sudo docker compose exec sauvegarde python backup.py` |
| Copier les sauvegardes hors de Docker | `sudo docker compose cp sauvegarde:/sauvegardes ./copie` |

Les sauvegardes restent 14 jours, **sur le même serveur**. Copiez-les régulièrement ailleurs :
si le serveur est perdu, elles le sont aussi.

Ne lancez jamais `docker compose down -v` : `-v` efface les comptes et les sauvegardes.

### Restaurer une sauvegarde

```bash
sudo docker compose exec sauvegarde ls /sauvegardes
sudo docker compose stop site
sudo docker compose exec sauvegarde python backup.py --restore comptes-AAAA-MM-JJ-HHMMSS.db
sudo docker compose up -d
```

## Render, Railway et autres

Le `Dockerfile` y marche aussi, sans `compose.yaml`. Le disque y est souvent effacé à chaque
mise à jour : créez une base PostgreSQL chez l'hébergeur et réglez `SECRET_KEY`,
`USERS_DATABASE_URL` (l'adresse de cette base), `SITE_URL` (avec `https://`), `COOKIE_SECURE=1`
et l'accès SMTP. Ne réglez pas `DATABASE_URL` : les recettes sont déjà dans l'image. Activez
aussi les sauvegardes de la base chez l'hébergeur. Vérifiez qu'il télécharge les fichiers Git LFS.
