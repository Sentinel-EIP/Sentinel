"""Collecte des bougies : reprise, idempotence, pagination, erreurs."""

from datetime import UTC, datetime, timedelta
from typing import Any, get_args

import httpx
import pytest
from celery.exceptions import SoftTimeLimitExceeded
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlmodel import Session, select

from app import worker
from app.core.config import Settings
from app.models import Asset, Candle
from app.models.base import as_utc
from app.services import market

NOW = datetime(2026, 10, 4, 12, 30, tzinfo=UTC)
HOUR_MS = 3_600_000


def fake_binance(calls: list[dict[str, Any]], page_size: int = 1000) -> httpx.Client:
    """Binance factice : bougies 1h de startTime jusqu'a NOW (la courante non close)."""

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        calls.append(params)
        if params["symbol"] == "INCONNU":
            return httpx.Response(400, json={"code": -1121, "msg": "Invalid symbol."})
        start = int(params["startTime"])
        end = int(params.get("endTime", market.to_ms(NOW)))
        rows: list[list[int | str]] = []
        t = start - start % HOUR_MS
        while t <= end and len(rows) < page_size:
            price = 100 + (t // HOUR_MS) % 7
            rows.append(
                [
                    t,
                    str(price),
                    str(price + 2),
                    str(price - 1),
                    str(price + 1),
                    "3.5",
                    t + HOUR_MS - 1,
                ]
            )
            t += HOUR_MS
        return httpx.Response(200, json=rows)

    return httpx.Client(base_url="https://binance.test", transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Les relances n'attendent pas pendant les tests ; les attentes sont notees."""
    waits: list[float] = []
    monkeypatch.setattr(market.time, "sleep", waits.append)
    return waits


def count(session: Session) -> int:
    return len(session.exec(select(Candle)).all())


def test_premier_passage_puis_reprise(session: Session) -> None:
    calls: list[dict[str, Any]] = []
    client = fake_binance(calls)
    written = market.collect_symbol(session, client, "BTCEUR", "1h", NOW, backfill_days=2)
    # 2 jours d'historique, sans la bougie en cours (12:00-13:00 non close).
    assert written == 48
    assert market.last_candle_ts(session, "BTCEUR", "1h") == datetime(2026, 10, 4, 11, tzinfo=UTC)

    # Reprise : demande a partir de la bougie suivante, rien de nouveau a ecrire.
    assert market.collect_symbol(session, client, "BTCEUR", "1h", NOW, backfill_days=2) == 0
    assert int(calls[-1]["startTime"]) == market.to_ms(datetime(2026, 10, 4, 12, tzinfo=UTC))
    candle = session.exec(select(Candle)).first()
    assert candle is not None
    assert candle.source == "binance"
    assert candle.collected_at is not None
    assert as_utc(candle.collected_at) == NOW
    assert count(session) == 48


def test_une_bougie_a_peine_fermee_attend_le_passage_suivant() -> None:
    """Horloge du serveur en avance de quelques secondes : la bougie de 12 h est encore ouverte
    chez Binance. Enregistree, elle garderait pour toujours un prix provisoire."""
    noon = datetime(2026, 10, 4, 12, tzinfo=UTC)
    opened = market.to_ms(noon)
    rows = [[opened, "1", "2", "0.5", "1.5", "10", opened + HOUR_MS - 1]]
    just_closed = noon + timedelta(hours=1, seconds=3)
    assert market.parse_klines("BTCEUR", "1h", rows, just_closed) == []
    next_pass = just_closed + timedelta(minutes=15)
    assert len(market.parse_klines("BTCEUR", "1h", rows, next_pass)) == 1


def test_upsert_idempotent(session: Session) -> None:
    rows = [[0, "1", "2", "0.5", "1.5", "10", HOUR_MS - 1]]
    first = market.parse_klines("BTCEUR", "1h", rows, NOW)
    market.upsert_candles(session, first)
    corrected = [[0, "1", "2", "0.5", "1.8", "11", HOUR_MS - 1]]
    market.upsert_candles(session, market.parse_klines("BTCEUR", "1h", corrected, NOW))
    candle = session.exec(select(Candle)).one()
    assert (candle.close, candle.volume) == (1.8, 11)
    assert market.upsert_candles(session, []) == 0


def test_pagination(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(market, "PAGE_SIZE", 10)
    calls: list[dict[str, Any]] = []
    written = market.collect_symbol(
        session, fake_binance(calls, page_size=10), "BTCEUR", "1h", NOW, backfill_days=1
    )
    assert written == 24
    assert len(calls) == 3


def test_timeframe_inconnu(session: Session) -> None:
    with pytest.raises(ValueError, match="timeframe inconnu"):
        market.collect_symbol(session, fake_binance([]), "BTCEUR", "3h", NOW, 1)


def test_lecture_ordre_chronologique(session: Session) -> None:
    market.collect_symbol(session, fake_binance([]), "BTCEUR", "1h", NOW, backfill_days=1)
    last = market.read_candles(session, "BTCEUR", "1h", limit=5)
    assert [as_utc(c.ts).hour for c in last] == [7, 8, 9, 10, 11]
    before = market.read_candles(
        session, "BTCEUR", "1h", limit=2, end=datetime(2026, 10, 4, 9, tzinfo=UTC)
    )
    assert [as_utc(c.ts).hour for c in before] == [8, 9]


def test_tache_celery(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """Un symbole en erreur n'empeche pas les autres."""
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "engine", engine)
    with Session(engine) as s:
        s.add(Asset(symbol="BTCEUR", base="BTC", quote="EUR", name="Bitcoin"))
        s.add(Asset(symbol="INCONNU", base="X", quote="EUR", name="Inconnu"))
        s.add(Asset(symbol="ETHEUR", base="ETH", quote="EUR", name="Ether", is_active=False))
        s.commit()
    monkeypatch.setattr(worker.settings, "MARKET_TIMEFRAMES", "1h")
    monkeypatch.setattr(worker.settings, "MARKET_BACKFILL_DAYS", 1)
    fake = fake_binance([])

    def client_factory(**_: Any) -> httpx.Client:
        return fake

    monkeypatch.setattr(worker.httpx, "Client", client_factory)
    monkeypatch.setattr(worker, "datetime", _FixedNow)
    result = worker.collect_candles.run()
    assert result == {"BTCEUR:1h": 24, "INCONNU:1h": -1}


class _FixedNow(datetime):
    @classmethod
    def now(cls, tz: Any = None) -> "_FixedNow":
        return cls.fromtimestamp(NOW.timestamp(), tz)


def test_tache_interrompue_au_dela_de_la_limite_souple(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La limite souple arrete le passage au lieu d'etre prise pour l'echec
    d'un symbole : les symboles suivants ne sont pas collectes."""
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "engine", engine)
    with Session(engine) as s:
        s.add(Asset(symbol="BTCEUR", base="BTC", quote="EUR", name="Bitcoin"))
        s.add(Asset(symbol="ETHEUR", base="ETH", quote="EUR", name="Ether"))
        s.commit()
    monkeypatch.setattr(worker.settings, "MARKET_TIMEFRAMES", "1h")
    seen: list[str] = []

    def too_long(_session: Session, _client: httpx.Client, symbol: str, *_: Any) -> int:
        seen.append(symbol)
        raise SoftTimeLimitExceeded()

    monkeypatch.setattr(market, "collect_symbol", too_long)
    with pytest.raises(SoftTimeLimitExceeded):
        worker.collect_candles.run()
    assert seen == ["BTCEUR"]


def test_collecte_bornee_dans_le_temps() -> None:
    """Une tache bloquee est interrompue, une tache restee en file expire."""
    task = worker.collect_candles
    assert task.soft_time_limit is not None
    assert task.time_limit is not None
    assert task.soft_time_limit < task.time_limit < worker.COLLECT_EVERY
    entry = worker.celery_app.conf.beat_schedule["collect-candles"]
    assert task.time_limit < entry["options"]["expires"] < entry["schedule"]


def test_reglages_marche() -> None:
    assert market.CANDLE_DURATIONS["1d"] == timedelta(days=1)
    # Une seule liste d'unites de temps : celle des routes est celle de la collecte.
    assert set(get_args(market.Timeframe)) == set(market.CANDLE_DURATIONS)
    assert worker.settings.market_timeframes == [
        t.strip() for t in worker.settings.MARKET_TIMEFRAMES.split(",")
    ]


@pytest.mark.parametrize("value", ["1h,3h", "1h,1m", "1H"])
def test_unite_de_temps_inconnue_refusee_au_demarrage(value: str) -> None:
    with pytest.raises(ValidationError, match="unites de temps inconnues"):
        Settings(MARKET_TIMEFRAMES=value)


def test_collecte_au_demarrage_du_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(worker.celery_app, "send_task", lambda name, **_: sent.append(name))
    worker.collect_on_start(sender=None)
    assert sent == ["sentinel.collect_candles"]
