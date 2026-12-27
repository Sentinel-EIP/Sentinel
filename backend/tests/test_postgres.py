"""Comportements propres a PostgreSQL/TimescaleDB, que SQLite ne reproduit pas.

Lances seulement avec TEST_DATABASE_URL (la CI) : toute la suite tourne alors
sur PostgreSQL, et ces tests ajoutent ce que SQLite ignorerait (cles
etrangeres, fuseaux horaires, hypertable). Le schema vient des migrations
(conftest.py) ; leur accord avec les modeles est verifie par alembic check dans
le smoke test (_docker.yml).
"""

from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, text
from sqlmodel import Session, col, select

from app.models import Asset, AuditLog, Candle, PasswordReset, User, UserSession
from app.models.base import as_utc
from app.services import accounts
from app.services.market import active_symbols, upsert_candles
from tests.conftest import TEST_DATABASE_URL, alembic_config

pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL absent")


def test_bougies_en_hypertable(engine: Engine) -> None:
    with engine.connect() as conn:
        hypertables = conn.execute(
            text("SELECT hypertable_name FROM timescaledb_information.hypertables")
        ).scalars()
        assert list(hypertables) == ["candles"]


def test_suppression_d_un_compte(engine: Engine) -> None:
    with Session(engine) as s:
        user = User(email="alice@example.com", password_hash="h")
        s.add(user)
        s.commit()
        s.refresh(user)
        assert user.id is not None
        accounts.open_session(s, user)
        accounts.create_password_reset(s, user)
        s.add(AuditLog(user_id=user.id, action="login", detail={}))
        s.commit()

        s.exec(delete(User).where(col(User.id) == user.id))
        s.commit()
        # Sessions et liens partent avec le compte ; le journal reste, anonyme.
        assert s.exec(select(UserSession)).all() == []
        assert s.exec(select(PasswordReset)).all() == []
        assert s.exec(select(AuditLog.user_id)).all() == [None]


def test_fin_avec_decalage_horaire(
    client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]
) -> None:
    start = datetime(2026, 10, 1, tzinfo=UTC)
    with Session(engine) as s:
        upsert_candles(
            s,
            [
                Candle(
                    symbol="BTCEUR",
                    timeframe="1h",
                    ts=start + timedelta(hours=h),
                    open=100,
                    high=101,
                    low=99,
                    close=100,
                    volume=1,
                )
                for h in range(24)
            ],
        )
    # 12:00 a Paris (+02:00) = 10:00 UTC : derniere bougie de 10:00 UTC.
    r = client.get(
        "/market/candles",
        params={"symbol": "BTCEUR", "end": "2026-10-01T12:00:00+02:00"},
        headers=logged_in_as_alice,
    )
    assert r.status_code == 200
    assert r.json()[-1]["ts"] == "2026-10-01T10:00:00Z"


def test_migrations_se_defont_et_se_refont(engine: Engine) -> None:
    # Regle : chaque migration se defait sans perdre ni refuser les donnees
    # reelles (email de plus de 64 caracteres, bougies dans un bloc compresse),
    # puis toute la chaine se rejoue jusqu'a head. Un retour arriere qui echoue
    # le jour ou on en a besoin (migration ratee en prod) ne sert a rien.
    long_email = "a" * 70 + "@example.com"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (email, password_hash, is_active, created_at, is_admin) "
                "VALUES (:email, 'h', true, now(), false)"
            ),
            {"email": long_email},
        )
        conn.execute(
            text(
                "INSERT INTO candles (symbol, timeframe, ts, open, high, low, close, volume) "
                "SELECT 'BTCEUR', '1h', g, 1, 2, 0.5, 1.5, 10 FROM generate_series("
                "now() - interval '60 days', now() - interval '40 days', interval '1 hour') g"
            )
        )
        conn.execute(
            text(
                "SELECT compress_chunk(c) "
                "FROM show_chunks('candles', older_than => interval '30 days') c"
            )
        )
    cfg = alembic_config(TEST_DATABASE_URL)
    head = ScriptDirectory.from_config(cfg).get_current_head()

    command.downgrade(cfg, "0002")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT username FROM users")).scalars().all() == [long_email]

    command.downgrade(cfg, "base")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT to_regclass('users')")).scalar() is None
    command.upgrade(cfg, "head")
    # Les connexions gardees par le pool ont prepare des requetes sur les tables
    # supprimees : les tests suivants doivent repartir de connexions neuves.
    engine.dispose()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == head
        hypertables = conn.execute(
            text("SELECT hypertable_name FROM timescaledb_information.hypertables")
        ).scalars()
        assert list(hypertables) == ["candles"]


def test_recollecte_dans_un_chunk_compresse(engine: Engine) -> None:
    # Regle : la recollecte des trous remonte jusqu'a MARKET_BACKFILL_DAYS (90 j),
    # alors que les bougies de plus de 30 jours sont compressees (migration 0001).
    # Ecrire dans un chunk compresse doit donc marcher : corriger une bougie
    # deja stockee (ON CONFLICT) et combler un trou.
    start = datetime(2026, 1, 1, tzinfo=UTC)

    def bougie(hour: int, close: float) -> Candle:
        return Candle(
            symbol="BTCEUR",
            timeframe="1h",
            ts=start + timedelta(hours=hour),
            open=100,
            high=110,
            low=90,
            close=close,
            volume=1,
        )

    with Session(engine) as s:
        upsert_candles(s, [bougie(h, 100) for h in range(48) if h != 10])
        s.execute(text("SELECT compress_chunk(c) FROM show_chunks('candles') c"))
        s.commit()
        compressed = s.execute(
            text(
                "SELECT bool_and(is_compressed) FROM timescaledb_information.chunks "
                "WHERE hypertable_name = 'candles'"
            )
        ).scalar_one()
        assert compressed is True

        assert upsert_candles(s, [bougie(5, 105), bougie(10, 101)]) == 2

        closes = {
            as_utc(c.ts): c.close
            for c in s.exec(select(Candle).where(col(Candle.symbol) == "BTCEUR")).all()
        }
    assert len(closes) == 48  # le trou est comble, aucun doublon
    assert closes[start + timedelta(hours=5)] == 105  # correction appliquee
    assert closes[start + timedelta(hours=10)] == 101


def test_migration_vers_les_paires_usdc(engine: Engine) -> None:
    # Decision du 20/12 (docs/API.md, partie 7) : les paires EUR ne sont plus
    # suivies, mais leurs bougies restent ; les paires USDC le deviennent. Le
    # retour arriere rend l'etat d'avant.
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO assets"
                " (symbol, base, quote, name, type, source, is_active, created_at)"
                " SELECT s, left(s, 3), 'EUR', s, 'crypto', 'binance', true, now()"
                " FROM unnest(ARRAY['BTCEUR', 'ETHEUR', 'SOLEUR']) s"
            )
        )
        conn.execute(
            text(
                "INSERT INTO candles (symbol, timeframe, ts, open, high, low, close, volume) "
                "VALUES ('BTCEUR', '1h', now(), 1, 2, 0.5, 1.5, 10)"
            )
        )
    cfg = alembic_config(TEST_DATABASE_URL)

    def suivis() -> list[tuple[str, str]]:
        engine.dispose()
        with Session(engine) as s:
            return [
                (a.symbol, a.quote)
                for a in s.exec(select(Asset).order_by(col(Asset.symbol)))
                if a.is_active
            ]

    command.downgrade(cfg, "0003")
    assert suivis() == [("BTCEUR", "EUR"), ("ETHEUR", "EUR"), ("SOLEUR", "EUR")]
    command.upgrade(cfg, "head")
    assert suivis() == [("BTCUSDC", "USDC"), ("ETHUSDC", "USDC"), ("SOLUSDC", "USDC")]
    with Session(engine) as s:
        assert active_symbols(s) == ["BTCUSDC", "ETHUSDC", "SOLUSDC"]
        assert s.exec(select(Candle.symbol)).all() == ["BTCEUR"]  # l'historique reste

    command.downgrade(cfg, "0003")
    assert suivis() == [("BTCEUR", "EUR"), ("ETHEUR", "EUR"), ("SOLEUR", "EUR")]
    command.upgrade(cfg, "head")
    engine.dispose()
