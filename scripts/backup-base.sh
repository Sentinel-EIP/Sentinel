#!/usr/bin/env bash
# Copie chiffree des sauvegardes de la base Sentinel hors du serveur (#191).
#
# A lancer sur le serveur, chaque nuit apres la sauvegarde du service `backup`
# (cron, docs/SAUVEGARDE-BASE.md). Chaque fichier de quotidien/ absent de la
# destination est chiffre avec age, puis envoye avec rclone. Rien a retenir d'un
# passage a l'autre : un envoi rate repart au suivant, pendant les 7 jours ou le
# serveur garde le fichier.
#
# Configuration : $BACKUP_CONFIG, par defaut ~/backup/backup-base.env
# (modele : scripts/backup-base.env.example). La cle PRIVEE age n'est jamais ici.
# Sortie differente de 0 : la copie du jour n'est pas garantie.
set -euo pipefail
umask 077

CONFIG=${BACKUP_CONFIG:-$HOME/backup/backup-base.env}
# shellcheck source=/dev/null
[ ! -f "$CONFIG" ] || . "$CONFIG"

CONTENEUR=${BACKUP_CONTAINER:-sentinel-backup}
DOSSIER=/sauvegardes/quotidien
JOURS_DISTANTS=30
AGE_MAX_MINUTES=$((26 * 60))   # une nuit, plus deux heures de marge

die() { echo "copie.echec $*" >&2; exit 1; }

[ -n "${BACKUP_REMOTE:-}" ] || die "BACKUP_REMOTE manquant (voir $CONFIG)"
[ -n "${AGE_RECIPIENT:-}" ] || die "AGE_RECIPIENT manquant (voir $CONFIG)"
for outil in age rclone; do
  command -v "$outil" > /dev/null || die "$outil introuvable"
done
printf test | age -r "$AGE_RECIPIENT" > /dev/null 2>&1 \
  || die "AGE_RECIPIENT n'est pas une cle publique age valide"
DESTINATION=${BACKUP_REMOTE%/}

# Dossier propre a ce passage, vide a la fin quoi qu'il arrive.
TRAVAIL=$(mktemp -d)
trap 'rm -rf "$TRAVAIL"' EXIT

# Une sauvegarde de cette nuit existe-t-elle ? Sinon, renvoyer les anciennes
# donnerait l'impression que tout va bien.
recentes=$(docker exec "$CONTENEUR" find "$DOSSIER" -name '*.dump' -mmin "-$AGE_MAX_MINUTES") \
  || die "conteneur $CONTENEUR injoignable"
toutes=$(docker exec "$CONTENEUR" find "$DOSSIER" -name '*.dump') \
  || die "conteneur $CONTENEUR injoignable"

# 3 : le dossier n'existe pas encore, premier envoi. Il n'est pas cree a part : une cle B2
# limitee a un bucket n'a pas forcement le droit d'en creer un.
deja=$(rclone lsf --files-only "$DESTINATION") || [ $? = 3 ] || die "destination injoignable"

envoyees=0
# shellcheck disable=SC2013  # aucun espace dans ces noms, et une liste vide ne fait aucun tour
for fichier in $(sort <<< "$toutes"); do
  nom=$(basename "$fichier").age
  ! grep -qxF "$nom" <<< "$deja" || continue
  # Chiffre en flux : aucune copie en clair hors du conteneur.
  docker exec "$CONTENEUR" cat "$fichier" | age -r "$AGE_RECIPIENT" > "$TRAVAIL/$nom" \
    || die "chiffrement de $nom"
  # rclone compare la taille et l'empreinte de ce qui est arrive.
  rclone copyto "$TRAVAIL/$nom" "$DESTINATION/$nom" || die "envoi de $nom"
  rm "$TRAVAIL/$nom"
  envoyees=$((envoyees + 1))
  echo "copie.envoyee $nom"
done

[ -n "$recentes" ] || die "aucune sauvegarde de moins de 26 h dans $CONTENEUR"

# Purge en dernier : on n'arrive ici que si la copie de cette nuit est la-bas. Quand les
# sauvegardes echouent depuis un mois, les dernieres bonnes restent donc.
rclone delete --min-age "${JOURS_DISTANTS}d" --include 'sentinel-*.dump.age' "$DESTINATION" \
  || die "purge des copies de plus de $JOURS_DISTANTS jours"

echo "copie.ok $envoyees envoyee(s), $(rclone lsf --files-only "$DESTINATION" | wc -l) a destination"
if [ -n "${BACKUP_PING_URL:-}" ]; then
  # Un ping rate ne fait pas echouer la copie.
  curl -fsS -m 10 -o /dev/null "$BACKUP_PING_URL" || echo "copie.ping_echec" >&2
fi
