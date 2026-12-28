#!/bin/sh
# Sauvegarde de la base Sentinel : pg_dump (format custom) chaque nuit a
# BACKUP_HOUR, avec le role APPLICATIF (le superutilisateur reste dans db).
# Garde 7 sauvegardes quotidiennes et 4 hebdomadaires (celle du dimanche).
# Connexion par les variables libpq : PGHOST, PGUSER, PGPASSWORD, PGDATABASE.
# BACKUP_HOUR : heure de 0 a 23 (3 ou 03) ; toute autre valeur arrete le
# service au demarrage. BACKUP_PING_URL (facultatif) : adresse appelee apres
# chaque sauvegarde reussie (moniteur push : healthchecks.io, Uptime Kuma...) ;
# son silence signale une sauvegarde manquee. Vide : aucun appel.
#
#   sauvegarde-base.sh            boucle nocturne (service backup)
#   sauvegarde-base.sh maintenant une sauvegarde tout de suite
#
# Restauration : docs/SAUVEGARDE-BASE.md.
set -eu
DIR=/sauvegardes
HEURE=${BACKUP_HOUR:-03}

echec() {
  rm -f "$1"
  echo "sauvegarde.echec $(date -Iseconds)" >&2
  return 1
}

sauvegarder() {
  mkdir -p "$DIR/quotidien" "$DIR/hebdomadaire"
  # Reste d'une sauvegarde coupee net (redemarrage du serveur), vieux de plus d'un jour.
  find "$DIR" -name '*.part' -mtime +0 -delete
  f="$DIR/quotidien/sentinel-$(date +%Y%m%d-%H%M%S).dump"
  # .part puis mv : un fichier .dump est toujours complet et lisible.
  if ! pg_dump --format=custom --file="$f.part" || ! pg_restore --list "$f.part" >/dev/null; then
    echec "$f.part"
    return 1
  fi
  mv "$f.part" "$f"
  # Tout de suite : si le disque est plein, les vieilles sauvegardes font de la place.
  find "$DIR/quotidien" -name '*.dump' -mtime +6 -delete
  if [ "$(date +%u)" = 7 ]; then
    h="$DIR/hebdomadaire/$(basename "$f")"
    if ! cp "$f" "$h.part" || ! mv "$h.part" "$h"; then
      echec "$h.part"
      return 1
    fi
  fi
  find "$DIR/hebdomadaire" -name '*.dump' -mtime +27 -delete
  echo "sauvegarde.ok $f $(du -h "$f" | cut -f1)"
  if [ -n "${BACKUP_PING_URL:-}" ]; then
    # wget de busybox. Un ping rate ne fait pas echouer la sauvegarde.
    wget -q -T 10 -O /dev/null "$BACKUP_PING_URL" || echo "sauvegarde.ping_echec" >&2
  fi
}

if [ "${1:-}" = maintenant ]; then
  sauvegarder
  exit
fi

# Valeur refusee bruyamment (le conteneur redemarre en boucle, visible) plutot
# qu'une heure qui ne correspondrait jamais : aucune sauvegarde, sans erreur.
case "$HEURE" in
  [0-9]|[01][0-9]|2[0-3]) ;;
  *) echo "sauvegarde.config BACKUP_HOUR invalide ($HEURE) : heure de 0 a 23" >&2; exit 1 ;;
esac

echo "sauvegarde.planifiee chaque jour a ${HEURE}h ($(date +%Z))"
fait=""
while :; do
  # Comparaison en nombre : 03 et 3 designent la meme heure.
  if [ "$(date +%H)" -eq "$HEURE" ] && [ "$(date +%F)" != "$fait" ]; then
    # Relance ce fichier au lieu d'appeler la fonction : une version corrigee, installee par
    # un deploiement, sert des la nuit suivante sans recreer le conteneur.
    /bin/sh "$0" maintenant || true
    fait=$(date +%F)
  fi
  sleep 60
done
