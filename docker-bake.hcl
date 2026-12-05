# Les 4 images de Sentinel, pour `docker buildx bake` (utilise par la CI).
# Les noms sont ceux que la compose attend (projet « sentinel ») : la CI les
# construit une fois, puis `docker compose up --no-build` les demarre.
# Un service ajoute a la compose avec un `build:` doit etre ajoute ici.
# En local : `docker buildx bake -f docker-bake.hcl` (sans -f, bake lit aussi
# docker-compose.yml et exige ses secrets).

# La CI publie sur GHCR les images chargees, sans bake (_docker.yml). Publication
# a la main si besoin : REGISTRY="ghcr.io/sentinel-eip/" TAGS="dev,<sha>"
# docker buildx bake -f docker-bake.hcl --push. Sans REGISTRY, noms locaux.
variable "REGISTRY" { default = "" }
variable "TAGS" { default = "" }
# Commit construit, renvoye par /health (backend). _docker.yml le fixe au SHA
# construit ; en local, "dev".
variable "GIT_SHA" { default = "dev" }

function "noms" {
  params = [locaux, image]
  result = REGISTRY == "" ? locaux : [for t in split(",", TAGS) : "${REGISTRY}${image}:${t}"]
}

group "default" {
  targets = ["backend", "ml", "frontend", "proxy"]
}

# L'etape « prod » applique les correctifs de securite du systeme (apk/apt
# upgrade) : toujours reconstruite, sinon le cache figerait ceux d'un vieux build.
target "_commun" {
  context         = "."
  no-cache-filter = ["prod"]
  # Relie le paquet GHCR au depot (page, visibilite, droits).
  labels = { "org.opencontainers.image.source" = "https://github.com/Sentinel-EIP/Sentinel" }
}

target "backend" {
  inherits   = ["_commun"]
  dockerfile = "infra/docker/Dockerfile.backend"
  args       = { GIT_SHA = GIT_SHA }
  tags       = noms(["sentinel-api", "sentinel-worker", "sentinel-scheduler", "sentinel-feed"], "sentinel-backend")
  cache-from = ["type=gha,scope=backend"]
  cache-to   = ["type=gha,mode=max,scope=backend"]
}

target "ml" {
  inherits   = ["_commun"]
  dockerfile = "infra/docker/Dockerfile.ml"
  tags       = noms(["sentinel-ml"], "sentinel-ml")
  cache-from = ["type=gha,scope=ml"]
  cache-to   = ["type=gha,mode=max,scope=ml"]
}

target "frontend" {
  inherits   = ["_commun"]
  dockerfile = "infra/docker/Dockerfile.frontend"
  tags       = noms(["sentinel-frontend"], "sentinel-frontend")
  cache-from = ["type=gha,scope=frontend"]
  cache-to   = ["type=gha,mode=max,scope=frontend"]
}

target "proxy" {
  inherits   = ["_commun"]
  dockerfile = "infra/docker/Dockerfile.proxy"
  tags       = noms(["sentinel-proxy"], "sentinel-proxy")
  cache-from = ["type=gha,scope=proxy"]
  cache-to   = ["type=gha,mode=max,scope=proxy"]
}
