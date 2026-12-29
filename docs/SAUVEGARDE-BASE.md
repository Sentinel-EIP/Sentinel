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

## Copie hors du serveur

Une sauvegarde rangee sur la machine qu'elle protege disparait avec elle.
`scripts/backup-base.sh` en garde donc une copie ailleurs. **Il est pret, mais
pas encore installe** : voir « Ce qu'il manque » plus bas.

- Il chiffre chaque sauvegarde de `quotidien/` avec `age`, puis l'envoie avec
  `rclone`. Le chiffrement est necessaire : la base contient des donnees
  personnelles.
- Un envoi rate repart au passage suivant, pendant les 7 jours ou le serveur
  garde le fichier.
- Les copies de plus de 30 jours sont supprimees, seulement si celle de la nuit
  est bien arrivee.
- Un compte supprime reste donc jusqu'a 30 jours dans ces copies (#253 : a dire
  aux testeurs).
- Il s'arrete en erreur (`copie.echec`) s'il n'y a aucune sauvegarde de moins de
  26 h, si la destination ne repond pas, ou si la configuration est incomplete.

Les outils et la cle sont ceux des services de l'equipe : installation de
`rclone` et de `age`, creation de la paire de cles et du remote B2 dans
`docs/SAUVEGARDES.md`.

### Installation sur le serveur

```bash
mkdir -p ~/backup && cp scripts/backup-base.sh ~/backup/ && chmod 700 ~/backup/backup-base.sh
cp scripts/backup-base.env.example ~/backup/backup-base.env && chmod 600 ~/backup/backup-base.env
nano ~/backup/backup-base.env     # BACKUP_REMOTE, AGE_RECIPIENT (cle PUBLIQUE)
~/backup/backup-base.sh           # doit finir par « copie.ok »
```

Puis chaque nuit, par `crontab -e`, apres la sauvegarde de `BACKUP_HOUR` (03 h) :

```
30 3 * * *   $HOME/backup/backup-base.sh >> $HOME/backup/backup-base.log 2>&1
```

`BACKUP_PING_URL`, dans ce fichier, est appelee apres chaque copie reussie : un
moniteur alerte quand elle se tait.

### Restaurer depuis la copie

Sur une machine qui a la cle **privee** :

```bash
rclone copy "$BACKUP_REMOTE/<fichier>.dump.age" .
age -d -i sentinel-backup.key -o restaure.dump <fichier>.dump.age
```

Sur le serveur, hors de `quotidien/` pour ne pas etre renvoye :

```bash
docker compose cp restaure.dump backup:/sauvegardes/restaure.dump
```

Suivre ensuite la partie « Restauration » avec
`DUMP=/sauvegardes/restaure.dump`, puis supprimer les deux fichiers en clair.

Teste le 2026-12-29 avec un dossier local pour destination : fichier dechiffre
identique a l'original, base restauree avec ses comptes. **Pas encore teste avec
B2.**

### Ce qu'il manque

- le serveur de la beta (#214) ;
- un bucket B2 et une cle limitee a ce bucket (Jules) ;
- la cle publique `age` de l'equipe.
