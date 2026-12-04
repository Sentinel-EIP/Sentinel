"""Fixtures communes. Les tests tournent sur SQLite en memoire : les routes
n'utilisent que du SQL portable. Ce qui est propre a TimescaleDB (hypertable,
compression) est verifie par le smoke test de la CI (migrations + alembic check)."""

import os
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

import app.models  # noqa: F401 - enregistre les tables

os.environ.setdefault("API_SECRET_KEY", "test-" + "x" * 40)


@pytest.fixture
def engine() -> Generator[Engine, None, None]:
    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    # Cles etrangeres appliquees comme dans PostgreSQL (CASCADE, SET NULL) :
    # SQLite les ignore sans ce reglage.
    @event.listens_for(eng, "connect")
    def foreign_keys(connection: Any, _: Any) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine: Engine) -> Generator[Session, None, None]:
    with Session(engine) as s:
        yield s


@pytest.fixture
def client(engine: Engine) -> Generator[TestClient, None, None]:
    """Client de l'API branche sur la base SQLite du test."""
    from app.db.session import get_session
    from app.main import app

    def session_override() -> Generator[Session, None, None]:
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = session_override
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


PASSWORD = "mot-de-passe-solide"


def invite(engine: Engine, email: str, is_admin: bool = False) -> str:
    """Cree une invitation en base et renvoie son jeton."""
    from app.services import accounts

    with Session(engine) as s:
        _, token = accounts.create_invitation(s, email, None, is_admin)
        s.commit()
    return token


def register(client: TestClient, engine: Engine, email: str, is_admin: bool = False) -> None:
    token = invite(engine, email, is_admin)
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 201, r.text


@pytest.fixture
def auth_headers(client: TestClient, engine: Engine) -> dict[str, str]:
    """Connecte alice : le cookie de session reste dans le client de test.

    Renvoie des en-tetes vides, gardes pour que les tests restent lisibles
    (`headers=auth_headers` marque une requete authentifiee)."""
    register(client, engine, "alice@example.com")
    return {}


@pytest.fixture
def admin_headers(client: TestClient, engine: Engine) -> dict[str, str]:
    """Connecte admin@example.com, administrateur."""
    register(client, engine, "admin@example.com", is_admin=True)
    return {}
