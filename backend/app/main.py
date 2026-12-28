from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TypedDict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.routes import (
    admin,
    analysis,
    auth,
    behavior,
    bridge,
    gilet,
    health,
    live,
    market,
    market_risk,
    mt5,
    mt5_gilet,
    mt5_orders,
    portfolio,
    users,
)
from app.core.config import Settings, get_settings
from app.core.errors import ERROR_RESPONSES, install_error_handlers
from app.core.logging import REQUEST_ID_HEADER, configure_logging, log, request_id_middleware
from app.core.origin import check_origin
from app.core.security import check_secret_key
from app.core.sentry import init_sentry
from app.db.session import engine

configure_logging()
settings = get_settings()
init_sentry()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    check_secret_key()
    log.info("api.startup", environment=settings.ENVIRONMENT, version=settings.GIT_SHA)
    yield
    engine.dispose()  # ferme les connexions du pool a l'arret


class DocsUrls(TypedDict):
    docs_url: str | None
    redoc_url: str | None
    openapi_url: str | None


def docs_urls(settings: Settings) -> DocsUrls:
    """Swagger (/docs), ReDoc et le schema OpenAPI : servis en local seulement.

    En dev, http://localhost:8000/docs est pleinement utilisable : POST
    /auth/login y pose le cookie de session, puis les routes protegees
    repondent (docker-compose.dev.yml accepte l'origine localhost:8000). Hors
    local, ils sont coupes : derriere le proxy, ils ne marchaient de toute
    facon pas (prefixe /api retire par nginx)."""
    if settings.is_local:
        return DocsUrls(docs_url="/docs", redoc_url="/redoc", openapi_url="/openapi.json")
    return DocsUrls(docs_url=None, redoc_url=None, openapi_url=None)


app = FastAPI(
    title="Sentinel API",
    version="0.1.0",
    description="Outil d'aide a la decision pour les traders, oriente risque.",
    lifespan=lifespan,
    responses=ERROR_RESPONSES,
    **docs_urls(settings),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Lisible par le front de dev (autre origine), pour l'afficher dans une erreur.
    expose_headers=[REQUEST_ID_HEADER],
)

app.middleware("http")(check_origin)
# Ajoute en dernier, donc execute en premier : meme un refus d'origine (403)
# porte l'identifiant de requete.
app.middleware("http")(request_id_middleware)
install_error_handlers(app)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(admin.router)
app.include_router(market.router)
app.include_router(analysis.router)
app.include_router(market_risk.router)
app.include_router(gilet.router)
app.include_router(behavior.router)
app.include_router(portfolio.router)
app.include_router(live.router)
app.include_router(mt5.router)
app.include_router(mt5_gilet.router)
app.include_router(mt5_orders.router)
app.include_router(bridge.router)

# /metrics : scrape interne par Prometheus (api:8000/metrics), jamais expose par
# le proxy (infra/nginx/nginx.conf). Sous gunicorn, les compteurs des workers
# sont agreges via PROMETHEUS_MULTIPROC_DIR (gunicorn.conf.py).
Instrumentator().instrument(app).expose(app, include_in_schema=False)
