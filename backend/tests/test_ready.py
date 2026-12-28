"""/health/ready : 200 si tout repond, 503 sinon, sans detail d'erreur."""

import asyncio
from threading import Event
from time import monotonic
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

from app.api.routes import health
from app.core.config import get_settings
from app.main import app

client = TestClient(app)


def fake_ml(status_code: int | None) -> type:
    """Client httpx factice : repond status_code, ou leve si None."""

    class FakeClient:
        def __init__(self, **_: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *_: Any) -> None:
            pass

        async def get(self, url: str) -> httpx.Response:
            if status_code is None:
                raise httpx.ConnectError("injoignable")
            return httpx.Response(status_code)

    return FakeClient


def db_ok() -> None:
    pass


def db_down() -> None:
    raise ConnectionError("secret interne")


async def redis_ok() -> None:
    pass


async def redis_down() -> None:
    raise ConnectionError("secret interne")


# Regle : la sonde ne repond 200 que si la base, Redis et le ML repondent tous.
# Redis porte les prix en direct et les taches de fond : sans lui, l'application
# est degradee meme si la base et le ML repondent.
@pytest.mark.parametrize(
    ("db", "redis", "ml_status", "code", "checks"),
    [
        (db_ok, redis_ok, 200, 200, {"database": "ok", "redis": "ok", "ml": "ok"}),
        (db_down, redis_ok, 200, 503, {"database": "error", "redis": "ok", "ml": "ok"}),
        (db_ok, redis_down, 200, 503, {"database": "ok", "redis": "error", "ml": "ok"}),
        (db_ok, redis_ok, 500, 503, {"database": "ok", "redis": "ok", "ml": "error"}),
        (db_ok, redis_ok, None, 503, {"database": "ok", "redis": "ok", "ml": "error"}),
    ],
)
def test_ready(
    monkeypatch: pytest.MonkeyPatch,
    db: Any,
    redis: Any,
    ml_status: int | None,
    code: int,
    checks: dict[str, str],
) -> None:
    monkeypatch.setattr(health, "_check_database", db)
    monkeypatch.setattr(health, "_check_redis", redis)
    monkeypatch.setattr(health.httpx, "AsyncClient", fake_ml(ml_status))
    response = client.get("/health/ready")
    assert response.status_code == code
    assert response.json()["checks"] == checks
    assert "secret" not in response.text


def test_une_base_figee_ne_bloque_pas_la_sonde(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deja connectee, une base figee ne repond jamais : 503, pas une attente sans fin."""
    thawed = Event()
    monkeypatch.setattr(health, "DATABASE_TIMEOUT", 0.05)
    monkeypatch.setattr(health, "_check_database", lambda: thawed.wait(5))
    monkeypatch.setattr(health, "_check_redis", redis_ok)
    monkeypatch.setattr(health.httpx, "AsyncClient", fake_ml(200))
    started = monotonic()
    response = client.get("/health/ready")
    waited = monotonic() - started
    thawed.set()
    assert (response.status_code, response.json()["checks"]["database"]) == (503, "error")
    assert waited < 3


def test_check_redis_echoue_si_redis_injoignable(monkeypatch: pytest.MonkeyPatch) -> None:
    # Sans faux client : la vraie verification leve une erreur (que ready
    # transforme en "error"), au lieu de repondre ok.
    settings = get_settings().model_copy(update={"REDIS_HOST": "127.0.0.1", "REDIS_PORT": 1})
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    with pytest.raises(RedisConnectionError):
        asyncio.run(health._check_redis())
