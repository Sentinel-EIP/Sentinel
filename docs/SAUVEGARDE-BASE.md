# Sauvegarde et restauration de la base Sentinel

La base (PostgreSQL 18 + TimescaleDB) contient les comptes, le capital, les
limites et les positions des traders, les bougies et les resultats d'analyse.
Le service `backup` de la compose la sauvegarde chaque nuit.

## Ce qui est en place

- **Quand** : chaque jour a `BACKUP_HOUR` heures (03 par defaut, fuseau `TZ`),
  et avant chaque deploiement (`scripts/ci/deployer.sh`) : sans sauvegarde
  reussie, la mise a jour ne part pas.
- **Comment** : `pg_dump --format=custom`. Chaque fichier est relu par
  `pg_restore --list` avant d'etre garde ; un fichier `.dump` est donc
  toujours complet.
- **Avec quel role** : le role applicatif. Le superutilisateur reste dans le
  conteneur `db` (ADR 0001).
- **Ou** : volume `db-backups`.
  - `quotidien/` : 7 jours ;
  - `hebdomadaire/` : la sauvegarde du dimanche, 4 semaines.
- **Journal** : `docker compose logs backup` affiche `sauvegarde.ok <fichier>
  <taille>` ou `sauvegarde.echec`.

`pg_dump` affiche a chaque sauvegarde un avertissement sur des « circular
foreign-key constraints » de la table `continuous_agg`. Il vient du catalogue
de TimescaleDB et est sans effet sur un dump complet comme le notre.

## Commandes

```bash
# Sauvegarde immediate (avant une operation risquee)
docker compose exec backup sh /usr/local/bin/sauvegarde-base.sh maintenant

# Lister les sauvegardes
docker compose exec backup ls -lh /sauvegardes/quotidien /sauvegardes/hebdomadaire

# Copier une sauvegarde hors du conteneur
docker compose cp backup:/sauvegardes/quotidien/<fichier>.dump .
```

En local, `docker compose` s'ecrit
`docker compose -f docker-compose.yml -f docker-compose.dev.yml`.

## Restauration

Cette procedure a ete testee le 2026-12-03, apres la suppression complete du
volume de la base. Resultat : bougies, comptes et blocs compresses retrouves,
connexion d'un compte et ecriture par le role applicatif fonctionnelles.

Elle remplace **toute** la base par la sauvegarde choisie.

```bash
DUMP=/sauvegardes/quotidien/<fichier>.dump   # chemin dans le conteneur backup

# 1. Arreter ce qui ecrit dans la base (backup reste lance : il donne acces aux fichiers).
#    feed aussi : il fermerait les positions restaurees dont le stop est depasse.
docker compose stop api worker scheduler feed

# 2. Base vide. L'extension TimescaleDB est deja dans le modele des nouvelles
#    bases (template1), d'ou le IF NOT EXISTS.
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
  -c "DROP DATABASE \"$POSTGRES_DB\" WITH (FORCE)" -c "CREATE DATABASE \"$POSTGRES_DB\""'
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "CREATE EXTENSION IF NOT EXISTS timescaledb" -c "SELECT timescaledb_pre_restore()"'

# 3. Restauration (s'arrete a la premiere erreur)
docker compose exec -T backup cat "$DUMP" \
  | docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error'
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "SELECT timescaledb_post_restore()"'

# 4. Droits de la base recreee (revocations, search_path, invariant de l'ADR 0001)
docker compose exec -T db sh /docker-entrypoint-initdb.d/10-app-role.sh

# 5. Redemarrage
docker compose up -d
```

La sauvegarde doit venir de la meme version majeure de TimescaleDB que la
base ou on la restaure. Les images sont epinglees dans la compose.

## Pas encore fait : la copie hors du serveur

Une sauvegarde rangee sur la machine qu'elle protege disparait avec elle.
Il faut donc une copie ailleurs. La piste est la meme que pour les services
de l'equipe (`scripts/backup-cloud.sh`) : chiffrer avec `age`, puis envoyer
avec `rclone` vers Backblaze B2. Le chiffrement est necessaire : la base
contient des donnees personnelles.

Ce qu'il manque pour le faire :

- le serveur de la beta (#214) ;
- un bucket B2 et une cle limitee a ce bucket (Jules) ;
- la cle publique `age` de l'equipe.
