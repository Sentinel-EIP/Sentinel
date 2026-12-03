#!/bin/sh
# Sauvegarde de la base Sentinel : pg_dump (format custom) chaque nuit a
# BACKUP_HOUR, avec le role APPLICATIF (le superutilisateur reste dans db).
# Garde 7 sauvegardes quotidiennes et 4 hebdomadaires (celle du dimanche).
# Connexion par les variables libpq : PGHOST, PGUSER, PGPASSWORD, PGDATABASE.
#
#   sauvegarde-base.sh            boucle nocturne (service backup)
#   sauvegarde-base.sh maintenant une sauvegarde tout de suite
#
# Restauration : docs/SAUVEGARDE-BASE.md.
set -eu
DIR=/sauvegardes
HEURE=${BACKUP_HOUR:-03}

sauvegarder() {
  mkdir -p "$DIR/quotidien" "$DIR/hebdomadaire"
  f="$DIR/quotidien/sentinel-$(date +%Y%m%d-%H%M%S).dump"
  # .part puis mv : un fichier .dump est toujours complet et lisible.
  if ! pg_dump --format=custom --file="$f.part" || ! pg_restore --list "$f.part" >/dev/null; then
    rm -f "$f.part"
    echo "sauvegarde.echec $(date -Iseconds)" >&2
    return 1
  fi
  mv "$f.part" "$f"
  if [ "$(date +%u)" = 7 ]; then cp "$f" "$DIR/hebdomadaire/"; fi
  find "$DIR/quotidien" -name '*.dump' -mtime +6 -delete
  find "$DIR/hebdomadaire" -name '*.dump' -mtime +27 -delete
  echo "sauvegarde.ok $f $(du -h "$f" | cut -f1)"
}

if [ "${1:-}" = maintenant ]; then
  sauvegarder
  exit
fi

echo "sauvegarde.planifiee chaque jour a ${HEURE}h ($(date +%Z))"
fait=""
while :; do
  if [ "$(date +%H)" = "$HEURE" ] && [ "$(date +%F)" != "$fait" ]; then
    sauvegarder || true
    fait=$(date +%F)
  fi
  sleep 60
done
