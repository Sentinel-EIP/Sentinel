"""Sondes de sante. /health pour Docker, /health/ready pour la CI et le proxy."""

import anyio
import httpx
from fastapi import APIRouter, Response, status
from redis.asyncio import Redis
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import log
from app.db.session import engine

router = APIRouter(tags=["health"])

# Chaque dependance a 3 s : une base figee, deja connectee, ne repondrait jamais.
DATABASE_TIMEOUT = 3.0


@router.get("/health")
async def health() -> dict[str, str]:
    """Le processus repond. Ne teste aucune dependance, et n'attend pas un fil d'execution
    libre (async) : des analyses lentes les occupent parfois tous, et Docker croirait l'API
    en panne.

    version : commit de l'image deployee (GIT_SHA), pour relier un retour de
    testeur au code ; "dev" hors image publiee."""
    return {"status": "ok", "version": get_settings().GIT_SHA}


def _check_database() -> None:
    # Synchrone (psycopg) : appele dans un thread pour ne pas bloquer la boucle.
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


async def _check_redis() -> None:
    # Prix en direct (feed, WebSocket) et taches de fond (Celery) passent par
    # Redis. Delai court : un Redis bloque ne doit pas bloquer la sonde.
    redis = Redis.from_url(get_settings().redis_url, socket_timeout=3, socket_connect_timeout=3)
    try:
        await redis.ping()
    finally:
        await redis.aclose()


@router.get("/health/ready")
async def ready(response: Response) -> dict[str, object]:
    """Teste les dependances : base, Redis, service ML.

    503 si une dependance manque. Le detail de l'erreur part dans les logs,
    jamais dans la reponse : la route est publique via le proxy.
    """
    checks: dict[str, str] = {}

    try:
        with anyio.fail_after(DATABASE_TIMEOUT):
            await anyio.to_thread.run_sync(_check_database, abandon_on_cancel=True)
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        log.warning("health.database", error=type(exc).__name__)
        checks["database"] = "error"

    try:
        await _check_redis()
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001
        log.warning("health.redis", error=type(exc).__name__)
        checks["redis"] = "error"

    try:
        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(f"{get_settings().ML_SERVICE_URL}/health")
        if r.status_code != 200:
            log.warning("health.ml", status_code=r.status_code)
        checks["ml"] = "ok" if r.status_code == 200 else "error"
    except Exception as exc:  # noqa: BLE001
        log.warning("health.ml", error=type(exc).__name__)
        checks["ml"] = "error"

    healthy = all(v == "ok" for v in checks.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ok" if healthy else "degraded", "checks": checks}
