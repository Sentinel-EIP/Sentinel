"""Outils des tests du pont : lire les positions, compter des lignes, vieillir un message."""

from datetime import timedelta
from typing import Any

from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.broker.live import LiveState


def positions(client: TestClient, status: str | None = None) -> list[dict[str, Any]]:
    params = {"status": status} if status else {}
    found: list[dict[str, Any]] = client.get("/mt5/positions", params=params).json()
    return found


def count(engine: Engine, table: type) -> int:
    with Session(engine) as s:
        return len(s.exec(select(table)).all())


def grow_old(redis: FakeRedis, seconds: float) -> None:
    """Le dernier message date de `seconds` de plus."""
    [key] = redis.scan_iter("mt5:live:*")
    state = LiveState.model_validate_json(str(redis.get(key)))
    state.received_at -= timedelta(seconds=seconds)
    redis.set(key, state.model_dump_json())
