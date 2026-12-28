#!/usr/bin/env bash
# Tests de deployer.sh, lances par la CI (_docker.yml). Un faux docker, place
# devant le vrai, note chaque appel et repond selon le cas : rien n'est
# demarre, aucune image n'est tiree.
set -euo pipefail

ICI=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
ANCIEN=$(printf 'a%.0s' {1..40})
NOUVEAU=$(printf 'b%.0s' {1..40})

mkdir "$T/bin"
cat > "$T/bin/docker" <<'FAUX'
#!/usr/bin/env bash
echo "$*" >> "$APPELS"
case "$*" in
  login*) cat > /dev/null ;;
  "volume ls"*) [ -z "${VOLUME_ILLISIBLE:-}" ] || exit 1; echo "${VOLUME:-}" ;;
  *" run "*" backup maintenant") [ -z "${SAUVEGARDE_KO:-}" ] || exit 1; echo "sauvegarde.ok" ;;
  *" ps -aq") echo c1 ;;
  inspect*)
    # REDEMARRE : un redemarrage de plus a chaque lecture.
    n=${REDEMARRAGES:-0}
    [ -z "${REDEMARRE:-}" ] || n=$(grep -c '^inspect' "$APPELS")
    echo "/sentinel-feed ${ETAT:-running} $n" ;;
esac
FAUX
printf '#!/bin/sh\n' > "$T/bin/sleep"
chmod +x "$T/bin/docker" "$T/bin/sleep"

# Serveur neuf ; "deploye" : une version y tourne deja.
serveur() {
  rm -rf "$T/stack"
  mkdir -p "$T/stack"
  : > "$T/appels"
  if [ "${1:-}" = deploye ]; then echo "$ANCIEN" > "$T/stack/version-deployee"; fi
}
# Les reglages du faux docker (VOLUME=..., SAUVEGARDE_KO=1) precedent l'appel.
deployer() {
  mkdir -p "$T/stack/.arrivee-1/infra"
  cp "$ICI/deployer.sh" "$T/stack/.arrivee-1/"
  CODE=0
  printf jeton | APPELS="$T/appels" PATH="$T/bin:$PATH" \
    bash "$T/stack/.arrivee-1/deployer.sh" "$NOUVEAU" https://sentinel.example.org \
    > "$T/sortie" 2>&1 || CODE=$?
}
exiger() {  # $1 : ce qui est attendu ; le reste : la commande qui le verifie
  local quoi=$1; shift
  if "$@"; then echo "  ok   $quoi"; else
    echo "  RATE $quoi"; echo "--- sortie"; cat "$T/sortie"; echo "--- appels"; cat "$T/appels"; exit 1
  fi
}
reussi() { [ "$CODE" = 0 ]; }
refuse() { [ "$CODE" != 0 ]; }
rien_demarre() { ! grep -q ' up -d ' "$T/appels"; }
version() { [ "$(cat "$T/stack/version-deployee" 2>/dev/null)" = "$1" ]; }
jamais_deploye() { [ ! -e "$T/stack/version-deployee" ]; }
aucune_sauvegarde() { ! grep -q ' backup maintenant' "$T/appels"; }
quatre_secrets() { [ "$(grep -cE '^[A-Z_]+=[0-9a-f]{64}$' "$T/stack/.env")" = 4 ]; }
env_prive() { [ "$(stat -c %a "$T/stack/.env")" = 600 ]; }
rang() { grep -n -m1 -e "$1" "$T/appels" | cut -d: -f1; }
sauvegarde_avant_demarrage() { [ "$(rang ' backup maintenant')" -lt "$(rang ' up -d ')" ]; }

echo "Premier deploiement"
serveur
deployer
exiger "deploye" reussi
exiger "aucune sauvegarde demandee" aucune_sauvegarde
exiger "version notee" version "$NOUVEAU"
exiger "quatre secrets generes" quatre_secrets

echo "Mise a jour"
serveur deploye
VOLUME=sentinel-test_db-data-pg18 deployer
exiger "deployee" reussi
exiger "base sauvegardee avant le demarrage" sauvegarde_avant_demarrage

echo "Sauvegarde impossible"
serveur deploye
VOLUME=sentinel-test_db-data-pg18 SAUVEGARDE_KO=1 deployer
exiger "deploiement refuse" refuse
exiger "rien n'est remplace" rien_demarre
exiger "ancienne version toujours notee" version "$ANCIEN"

echo "Docker ne dit pas s'il y a une base"
serveur deploye
VOLUME_ILLISIBLE=1 deployer
exiger "deploiement refuse" refuse
exiger "rien n'est remplace" rien_demarre

echo "Un service redemarre en boucle"
serveur
REDEMARRE=1 deployer
exiger "deploiement en echec" refuse
exiger "version non notee" jamais_deploye

echo "Un service est arrete"
serveur
ETAT=exited deployer
exiger "deploiement en echec" refuse

echo "Un service a redemarre il y a longtemps"
serveur
REDEMARRAGES=3 deployer
exiger "deploye" reussi

echo ".env ecrit a la main, lisible par tous et sans saut de ligne final"
serveur
printf 'POSTGRES_PASSWORD=garde\nSENTRY_DSN=' > "$T/stack/.env"
chmod 644 "$T/stack/.env"
deployer
exiger "lisible par ce seul compte" env_prive
exiger "reglage existant intact" grep -qx 'SENTRY_DSN=' "$T/stack/.env"
exiger "secret existant inchange" grep -qx 'POSTGRES_PASSWORD=garde' "$T/stack/.env"
exiger "secret manquant sur sa propre ligne" grep -qE '^APP_DB_PASSWORD=[0-9a-f]{64}$' "$T/stack/.env"

echo "Tous les tests de deployer.sh passent"
