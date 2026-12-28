"""Fixtures communes.

Base de test : SQLite en memoire par defaut, sans aucun service. Avec
TEST_DATABASE_URL (la CI, voir .github/workflows/_backend.yml), toute la suite
tourne sur PostgreSQL/TimescaleDB, la base de la prod : schema cree par les
migrations (alembic upgrade head), tables videes avant chaque test. Exemple :
TEST_DATABASE_URL=postgresql+psycopg://sentinel_app:<mot de passe>@localhost:5432/sentinel_test
(role applicatif : les migrations refusent le superutilisateur).
"""

import os
from collections.abc import Generator
from pathlib import Path
from typing import Any

import fakeredis
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, make_url, text
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

# Avant tout import de app : les tests ne dependent pas de l'environnement. Le
# conteneur api de dev definit par exemple SMTP_HOST=mailpit (./scripts/dev.sh
# test) : sans cela, les emails des tests partiraient vraiment vers Mailpit.
os.environ.update(
    API_SECRET_KEY="test-" + "x" * 40,
    ENVIRONMENT="local",
    APP_URL="http://localhost:8080",
    API_CORS_ORIGINS="",
    SMTP_HOST="",
    MT5_ORDERS_ENABLED="false",
)

import app.models  # noqa: F401 - enregistre les tables
from tests.gilet_outils import BTC, ETH, FakeFeed, declare_capital

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")


def alembic_config(url: str) -> Config:
    """Configuration Alembic du depot, pointee sur la base de test."""
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


@pytest.fixture(scope="session")
def postgres_engine() -> Generator[Engine, None, None]:
    """Base de TEST_DATABASE_URL, migree une fois pour toute la session."""
    # Chaque test vide toutes les tables : jamais sur une base qui n'est pas de test.
    if "test" not in (make_url(TEST_DATABASE_URL).database or ""):
        pytest.exit("TEST_DATABASE_URL doit viser une base de test (nom contenant « test »)")
    command.upgrade(alembic_config(TEST_DATABASE_URL), "head")
    eng = create_engine(TEST_DATABASE_URL)
    yield eng
    eng.dispose()


@pytest.fixture
def engine(request: pytest.FixtureRequest) -> Generator[Engine, None, None]:
    """Base vide pour chaque test : PostgreSQL si TEST_DATABASE_URL, sinon SQLite."""
    if TEST_DATABASE_URL:
        eng: Engine = request.getfixturevalue("postgres_engine")
        # Vide aussi les actifs crees par la migration 0002 : meme depart que SQLite.
        tables = ", ".join(t.name for t in SQLModel.metadata.sorted_tables)
        with eng.begin() as conn:
            conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        yield eng
        return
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
    """Client de l'API branche sur la base du test."""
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
def logged_in_as_alice(client: TestClient, engine: Engine) -> dict[str, str]:
    """Connecte alice : le cookie de session reste dans le client de test.

    Renvoie des en-tetes vides, gardes pour que les tests restent lisibles
    (`headers=logged_in_as_alice` marque une requete authentifiee)."""
    register(client, engine, "alice@example.com")
    return {}


@pytest.fixture
def logged_in_as_admin(client: TestClient, engine: Engine) -> dict[str, str]:
    """Connecte admin@example.com, administrateur."""
    register(client, engine, "admin@example.com", is_admin=True)
    return {}


@pytest.fixture
def feed(client: TestClient, engine: Engine) -> Generator[FakeFeed, None, None]:
    """Flux de prix factice, en marche : BTCUSDC a 1 000 et ETHUSDC a 100, suivis en base."""
    from app.feed.latest import PriceReader, get_price_reader
    from app.models import Asset

    with Session(engine) as s:
        for symbol in (BTC, ETH):
            s.add(Asset(symbol=symbol, base=symbol[:3], quote="USDC", name=symbol))
        s.commit()
    redis = fakeredis.FakeRedis()
    client.app.dependency_overrides[get_price_reader] = (  # type: ignore[attr-defined]
        lambda: PriceReader(redis)
    )
    fake = FakeFeed(redis)
    fake.set_price(BTC, 1_000)
    fake.set_price(ETH, 100)
    yield fake
    redis.close()


@pytest.fixture
def mt5_redis(client: TestClient) -> Generator[fakeredis.FakeRedis, None, None]:
    """Redis factice du pont MT5 : codes d'appairage, etat du terminal."""
    from app.core.redis import get_redis

    redis = fakeredis.FakeRedis(decode_responses=True)
    client.app.dependency_overrides[get_redis] = lambda: redis  # type: ignore[attr-defined]
    yield redis
    redis.close()


@pytest.fixture
def trader(client: TestClient, engine: Engine, feed: FakeFeed) -> TestClient:
    """Alice connectee, avec un capital declare de 10 000 : 1 % = 100."""
    register(client, engine, "alice@example.com")
    declare_capital(client)
    return client
