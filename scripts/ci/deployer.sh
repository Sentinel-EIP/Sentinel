#!/usr/bin/env bash
# Deploie la stack sur le serveur. Le job de deploiement (_deploy.yml) copie
# les fichiers dans un dossier d'arrivee propre a son run, a l'interieur du
# dossier de la stack, puis lance ce script depuis ce dossier :
#   <stack>/.arrivee-<run>/deployer.sh <sha du commit> <APP_URL>
# Le jeton GHCR (lecture seule, valable le temps du job) arrive sur l'entree
# standard : jamais dans la ligne de commande, que les autres comptes voient.
set -euo pipefail

TAG=${1:?sha du commit manquant}
URL=${2:?APP_URL manquant}
[[ $TAG =~ ^[0-9a-f]{40}$ ]] || { echo "sha invalide : $TAG" >&2; exit 1; }
[[ $URL =~ ^https://[A-Za-z0-9.-]+(:[0-9]+)?/?$ ]] || { echo "APP_URL invalide : $URL" >&2; exit 1; }

ARRIVEE=$(cd "$(dirname "$0")" && pwd)
cd "$ARRIVEE/.."

# Un deploiement a la fois sur ce serveur, meme si un job annule a laisse le
# precedent tourner : le suivant attend son tour.
exec 9> .verrou
flock 9
cp -R "$ARRIVEE"/. .
rm -rf "$ARRIVEE"
# Scripts montes dans les conteneurs (initialisation de la base, sauvegarde) :
# lisibles par leur utilisateur (postgres), sinon le role applicatif n'est
# jamais cree.
chmod -R a+rX infra

umask 077   # a partir d'ici : .env et deploy.env lisibles par ce seul compte

# Secrets de la stack : generes sur le serveur, jamais transmis ni copies
# ailleurs. Ceux qui manquent sont ajoutes ; un secret existant ne change
# jamais (la base et Redis gardent ceux de leur creation).
touch .env
for v in POSTGRES_PASSWORD APP_DB_PASSWORD REDIS_PASSWORD API_SECRET_KEY; do
  if ! grep -q "^$v=" .env; then
    echo "$v=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')" >> .env
    echo "== $v ajoute au .env (aleatoire)"
  fi
done

# Reglages sans secret, reecrits a chaque deploiement.
printf '%s\n' "ENVIRONMENT=production" "APP_URL=$URL" "IMAGE_TAG=$TAG" > deploy.env

# Nom de projet propre au serveur de test : une stack de dev lancee depuis un
# clone « Sentinel » (projet « sentinel ») n'a pas les memes volumes. Les
# container_name fixes empechent de toute facon deux stacks sur une machine.
compose() {
  docker compose -p sentinel-test -f docker-compose.yml -f docker-compose.deploy.yml \
    --env-file .env --env-file deploy.env "$@"
}

echo "== Images du commit $TAG"
# Connexion a GHCR le temps du pull seulement (sentinel-ml est prive).
trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT
docker login ghcr.io -u deploy --password-stdin >/dev/null
compose pull --quiet
docker logout ghcr.io >/dev/null

# Sauvegarde AVANT de demarrer la nouvelle version : l'api applique les
# migrations a son demarrage, et une migration ratee ou un bug qui abime les
# donnees doivent pouvoir etre annules. Pas de sauvegarde : pas de deploiement.
# Premier deploiement : aucune base encore, rien a sauvegarder.
if [ -n "$(compose ps -q --status running backup)" ]; then
  echo "== Sauvegarde de la base avant la mise a jour"
  if ! compose exec -T backup /bin/sh /usr/local/bin/sauvegarde-base.sh maintenant; then
    echo "Sauvegarde impossible : deploiement arrete, l'ancienne version tourne encore." >&2
    exit 1
  fi
else
  echo "== Pas de service backup en marche (premier deploiement) : pas de sauvegarde"
fi

echo "== Demarrage (attend le healthcheck de chaque service)"
if ! compose up -d --no-build --wait --wait-timeout 300 --remove-orphans; then
  # Etat seulement : les journaux Actions sont publics. Les journaux des
  # services restent sur le serveur (docker compose -p sentinel-test logs).
  compose ps --all --format 'table {{.Service}}\t{{.State}}\t{{.Status}}'
  exit 1
fi

echo "== Controle de sante a travers le proxy"
# 503 si la base, Redis ou le service ML ne repondent pas : wget echoue.
compose exec -T proxy wget -qO- http://127.0.0.1:8080/api/health/ready
echo
echo "$TAG" > version-deployee

# Images de Sentinel construites il y a plus de 7 jours et plus utilisees par
# aucun conteneur : le disque ne se remplit pas.
docker image prune -af --filter "until=168h" \
  --filter "label=org.opencontainers.image.source=https://github.com/Sentinel-EIP/Sentinel" >/dev/null
echo "== Deploye : $TAG"
