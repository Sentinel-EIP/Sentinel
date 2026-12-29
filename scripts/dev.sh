#!/usr/bin/env bash
# Point d'entree unique pour l'environnement de developpement.
#   ./scripts/dev.sh up|down|logs|ps|migrate|test|lint|shell|psql|db-roles|reset
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.dev.yml"

[ -f .env ] || { echo "Absence de .env — copier .env.example puis le remplir."; exit 1; }
# Le .env contient les secrets : lisible par son seul proprietaire, a chaque appel.
case "$(ls -l .env)" in
  -rw-------*|-r--------*) ;;
  *) chmod 600 .env && echo "Droits de .env ramenes a 600 (il contient les secrets)." ;;
esac

# (Re)cree le role applicatif Postgres. Idempotent ; `up -d` recree db si le
# .env a change, pour que le script lise les valeurs a jour.
db_roles() {
  $COMPOSE up -d --wait db
  $COMPOSE exec -T db sh /docker-entrypoint-initdb.d/10-app-role.sh
}

case "${1:-help}" in
  up)
    # node_modules du frontend vit dans un volume anonyme, qui masquerait les
    # dependances de la nouvelle image (npm ci) : on le jette a chaque up.
    $COMPOSE rm -fsv frontend >/dev/null 2>&1 || true
    # Point de montage de ce volume. Absent, Docker le cree au nom de root sous Linux, et
    # `npm ci` echoue ensuite sur le poste (EACCES).
    mkdir -p frontend/node_modules
    # Role applicatif AVANT l'api, qui applique les migrations a son demarrage
    # avec ce role (volume cree avant le role : il est cree ici).
    db_roles >/dev/null
    $COMPOSE up -d --build
    echo
    echo "  API      http://localhost:8000/docs"
    echo "  ML       http://localhost:8100/docs"
    echo "  Front    http://localhost:5173"
    ;;
  down)    $COMPOSE down ;;
  logs)    $COMPOSE logs -f ${2:+"$2"} ;;   # sans service : tous
  ps)      $COMPOSE ps ;;
  migrate) $COMPOSE exec api alembic upgrade head ;;   # aussi fait au demarrage de l'api
  revision)
    [ -n "${2:-}" ] || { echo "Usage : ./scripts/dev.sh revision \"message\""; exit 1; }
    $COMPOSE exec api alembic revision --autogenerate -m "$2"
    ;;
  test)
    $COMPOSE exec api pytest
    $COMPOSE exec ml pytest
    $COMPOSE exec frontend npm run test
    ;;
  lint)      # memes verifications que la CI
    $COMPOSE exec api sh -c 'ruff check . && ruff format --check . && mypy app tests'
    $COMPOSE exec ml sh -c 'ruff check . && ruff format --check . && mypy app'
    $COMPOSE exec frontend sh -c 'npm run lint && npx tsc -b'
    ;;
  shell)   $COMPOSE exec "${2:-api}" bash ;;
  psql)      # role applicatif, jamais le superutilisateur (docs/adr/0001)
    # shellcheck disable=SC2016  # variables developpees dans le conteneur db
    $COMPOSE exec db sh -c \
      'PGPASSWORD="$APP_DB_PASSWORD" exec psql -h 127.0.0.1 -U "$APP_DB_USER" -d "$POSTGRES_DB"'
    ;;
  db-roles) db_roles ;;
  reset)
    read -rp "Supprimer TOUTES les donnees locales (db, redis, modeles) ? [oui/N] " ok
    [ "$ok" = "oui" ] && $COMPOSE down -v || echo "annule"
    ;;
  *)
    sed -n '2,4p' "$0"
    ;;
esac
