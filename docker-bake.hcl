# Les 4 images de Sentinel, pour `docker buildx bake` (utilise par la CI).
# Les noms sont ceux que la compose attend (projet « sentinel ») : la CI les
# construit une fois, puis `docker compose up --no-build` les demarre.
# Un service ajoute a la compose avec un `build:` doit etre ajoute ici.
# En local : `docker buildx bake -f docker-bake.hcl` (sans -f, bake lit aussi
# docker-compose.yml et exige ses secrets).

group "default" {
  targets = ["backend", "ml", "frontend", "proxy"]
}

# L'etape « prod » applique les correctifs de securite du systeme (apk/apt
# upgrade) : toujours reconstruite, sinon le cache figerait ceux d'un vieux build.
target "_commun" {
  context         = "."
  no-cache-filter = ["prod"]
}

target "backend" {
  inherits   = ["_commun"]
  dockerfile = "infra/docker/Dockerfile.backend"
  tags       = ["sentinel-api", "sentinel-worker", "sentinel-scheduler"]
  cache-from = ["type=gha,scope=backend"]
  cache-to   = ["type=gha,mode=max,scope=backend"]
}

target "ml" {
  inherits   = ["_commun"]
  dockerfile = "infra/docker/Dockerfile.ml"
  tags       = ["sentinel-ml"]
  cache-from = ["type=gha,scope=ml"]
  cache-to   = ["type=gha,mode=max,scope=ml"]
}

target "frontend" {
  inherits   = ["_commun"]
  dockerfile = "infra/docker/Dockerfile.frontend"
  tags       = ["sentinel-frontend"]
  cache-from = ["type=gha,scope=frontend"]
  cache-to   = ["type=gha,mode=max,scope=frontend"]
}

target "proxy" {
  inherits   = ["_commun"]
  dockerfile = "infra/docker/Dockerfile.proxy"
  tags       = ["sentinel-proxy"]
  cache-from = ["type=gha,scope=proxy"]
  cache-to   = ["type=gha,mode=max,scope=proxy"]
}
