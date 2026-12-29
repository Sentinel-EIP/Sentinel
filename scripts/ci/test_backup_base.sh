#!/usr/bin/env bash
# Tests de backup-base.sh, lances par la CI (_docker.yml). Vrais age et rclone, avec
# un dossier local pour destination. Seul docker est faux : il lit un dossier a la
# place du volume du conteneur backup.
set -euo pipefail

SCRIPT=$(cd "$(dirname "$0")/.." && pwd)/backup-base.sh
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir "$T/bin"
cat > "$T/bin/docker" <<'FAUX'
#!/usr/bin/env bash
# docker exec <conteneur> <commande> : /sauvegardes devient $VOLUME
[ -z "${CONTENEUR_ARRETE:-}" ] || exit 1
# Arrete entre deux appels : le premier (-mmin) a repondu, pas le suivant.
[ -z "${ARRETE_ENSUITE:-}" ] || [[ "$*" == *-mmin* ]] || exit 1
shift 2
if [ "$1" = cat ] && [ -n "${LECTURE_COUPEE:-}" ]; then head -c 5 "${2/#\/sauvegardes/$VOLUME}"; exit 1; fi
"${@/#\/sauvegardes/$VOLUME}" | { [ "$1" = cat ] && cat || sed "s|^$VOLUME|/sauvegardes|"; }
FAUX
chmod +x "$T/bin/docker"
age-keygen -o "$T/cle" 2> /dev/null
PUBLIQUE=$(age-keygen -y "$T/cle")

nouveau() {
  VOLUME=$(mktemp -d "$T/volume.XXXX"); DISTANT=$(mktemp -d "$T/distant.XXXX")
  mkdir "$VOLUME/quotidien"
}
sauvegarde() {  # $1 : nom ; $2 : age, au format de touch -d
  echo "contenu de $1" > "$VOLUME/quotidien/sentinel-$1.dump"
  touch -d "$2" "$VOLUME/quotidien/sentinel-$1.dump"
}
# Les reglages (AGE_RECIPIENT=, CONTENEUR_ARRETE=1...) precedent l'appel.
copier() {
  CODE=0
  env VOLUME="$VOLUME" BACKUP_CONFIG=/absent BACKUP_REMOTE="${BACKUP_REMOTE-$DISTANT}" \
    AGE_RECIPIENT="${AGE_RECIPIENT-$PUBLIQUE}" PATH="$T/bin:$PATH" TMPDIR="$T" \
    bash "$SCRIPT" > "$T/sortie" 2>&1 || CODE=$?
}
exiger() {  # $1 : ce qui est attendu ; le reste : la commande qui le verifie
  local quoi=$1; shift
  if "$@"; then echo "  ok   $quoi"; else
    echo "  RATE $quoi"; echo "--- sortie"; cat "$T/sortie"; ls -la "$DISTANT"; exit 1
  fi
}
reussi() { [ "$CODE" = 0 ]; }
echoue() { [ "$CODE" != 0 ] && grep -q "copie.echec .*$1" "$T/sortie"; }
a_destination() { [ "$(find "$DISTANT" -type f -printf '%f\n' | sort | tr '\n' ' ')" = "$*${*:+ }" ]; }
dechiffre() { [ "$(age -d -i "$T/cle" "$DISTANT/sentinel-$1.dump.age")" = "contenu de $1" ]; }
illisible() { ! grep -rq contenu "$DISTANT"; }
rien_ne_traine() { ! ls -d "$T"/tmp.* > /dev/null 2>&1; }
envoyees() { [ "$(grep -c '^copie.envoyee' "$T/sortie")" = "$1" ]; }

echo "Deux sauvegardes, destination vide"
nouveau; sauvegarde 1 "1 day ago"; sauvegarde 2 "1 hour ago"
copier
exiger "reussi" reussi
exiger "les deux sont la-bas" a_destination sentinel-1.dump.age sentinel-2.dump.age
exiger "la cle privee rend le contenu exact" dechiffre 2
exiger "rien n'est lisible sans la cle" illisible
exiger "aucun fichier ne reste sur le serveur" rien_ne_traine

echo "Premier envoi : le dossier n'existe pas encore a destination"
rm -r "$DISTANT"
copier
exiger "reussi" reussi
exiger "les deux sont la-bas" a_destination sentinel-1.dump.age sentinel-2.dump.age

echo "Deuxieme passage"
copier
exiger "reussi" reussi
exiger "rien n'est renvoye" envoyees 0

echo "Un envoi rate la veille"
rm "$DISTANT/sentinel-1.dump.age"
copier
exiger "seul le fichier manquant repart" envoyees 1
exiger "les deux sont la-bas" a_destination sentinel-1.dump.age sentinel-2.dump.age

echo "Purge des copies de plus de 30 jours"
touch -d "31 days ago" "$DISTANT/sentinel-1.dump.age"; rm "$VOLUME/quotidien/sentinel-1.dump"
touch -d "31 days ago" "$DISTANT/autre-fichier"
copier
exiger "l'ancienne copie est partie, pas le fichier d'un autre" a_destination autre-fichier sentinel-2.dump.age

echo "La sauvegarde de la nuit manque"
nouveau; sauvegarde 3 "2 days ago"
echo x > "$DISTANT/sentinel-0.dump.age"; touch -d "40 days ago" "$DISTANT/sentinel-0.dump.age"
copier
exiger "signale" echoue "moins de 26 h"
exiger "ce qui existe est envoye, rien n'est purge" a_destination sentinel-0.dump.age sentinel-3.dump.age

echo "Lecture coupee au milieu"
nouveau; sauvegarde 4 "1 hour ago"
LECTURE_COUPEE=1 copier
exiger "signale" echoue "chiffrement"
exiger "aucun fichier tronque a destination" a_destination
exiger "aucun fichier ne reste sur le serveur" rien_ne_traine

echo "Une panne ne passe pas pour « rien a envoyer »"
BACKUP_REMOTE=inconnu:bucket copier; exiger "destination injoignable" echoue "destination injoignable"
CONTENEUR_ARRETE=1 copier;           exiger "conteneur arrete" echoue "conteneur"
ARRETE_ENSUITE=1 copier;             exiger "conteneur arrete en route" echoue "conteneur"

echo "Rien ne part sans configuration complete"
BACKUP_REMOTE='' copier;            exiger "sans destination" echoue BACKUP_REMOTE
AGE_RECIPIENT='' copier;            exiger "sans cle" echoue AGE_RECIPIENT
AGE_RECIPIENT=age1faux copier;      exiger "cle invalide" echoue "cle publique"
exiger "rien a destination" a_destination
