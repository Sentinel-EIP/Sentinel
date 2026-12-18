#!/usr/bin/env bash
# Deploie la stack sur le serveur. Copie sur le serveur et lance par le job de
# deploiement (.github/workflows/_deploy.yml), dans le dossier de la compose :
#   deployer.sh <sha du commit> <APP_URL>
# Le jeton GHCR (lecture seule, valable le temps du job) arrive sur l'entree
# standard : jamais dans la ligne de commande, que les autres comptes voient.
set -euo pipefail
cd "$(dirname "$0")"

TAG=${1:?sha du commit manquant}
URL=${2:?APP_URL manquant}
case "$URL" in https://*) ;; *) echo "APP_URL doit etre en https : $URL" >&2; exit 1 ;; esac
umask 077   # .env et deploy.env lisibles par ce seul compte

# Secrets de la stack : crees une seule fois, sur le serveur, jamais transmis ni
# copies ailleurs. Les perdre ne coute que les donnees de ce serveur de test.
if [ ! -f .env ]; then
  for v in POSTGRES_PASSWORD APP_DB_PASSWORD REDIS_PASSWORD API_SECRET_KEY; do
    echo "$v=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
  done > .env
  echo "== .env cree (secrets aleatoires)"
fi

# Reglages sans secret, reecrits a chaque deploiement.
cat > deploy.env <<EOF
ENVIRONMENT=production
APP_URL=$URL
IMAGE_TAG=$TAG
EOF

compose() {
  docker compose -p sentinel -f docker-compose.yml -f docker-compose.deploy.yml \
    --env-file .env --env-file deploy.env "$@"
}

echo "== Images du commit $TAG"
# Connexion a GHCR le temps du pull seulement (sentinel-ml est prive).
trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT
docker login ghcr.io -u deploy --password-stdin >/dev/null
compose pull --quiet
docker logout ghcr.io >/dev/null

echo "== Demarrage (attend le healthcheck de chaque service)"
if ! compose up -d --no-build --wait --wait-timeout 300 --remove-orphans; then
  compose ps
  compose logs --no-color --tail 50
  exit 1
fi

echo "== Controle de sante a travers le proxy"
# 503 si la base ou le service ML ne repondent pas : wget echoue.
compose exec -T proxy wget -qO- http://127.0.0.1:8080/api/health/ready
echo
echo "$TAG" > version-deployee

# Images de Sentinel plus utilisees depuis 7 jours : le disque ne se remplit pas.
docker image prune -af --filter "until=168h" \
  --filter "label=org.opencontainers.image.source=https://github.com/Sentinel-EIP/Sentinel" >/dev/null
echo "== Deploye : $TAG"
