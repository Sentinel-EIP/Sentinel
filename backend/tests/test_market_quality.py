"""Donnees de marche : controle qualite, trous de l'historique, echecs de collecte,
table des actifs suivis."""

import math
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, delete, select

from app.models import Asset, Candle
from app.models.base import as_utc
from app.services import market
from tests.test_collect import HOUR_MS, NOW, fake_binance

T0 = datetime(2026, 10, 4, tzinfo=UTC)


@pytest.fixture(autouse=True)
def recorded_sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []
    monkeypatch.setattr(market.time, "sleep", waits.append)
    return waits


def candle(
    o: float = 100, h: float = 102, low: float = 99, c: float = 101, v: float = 1, hour: int = 0
) -> Candle:
    return Candle(
        symbol="BTCEUR",
        timeframe="1h",
        ts=T0 + timedelta(hours=hour),
        open=o,
        high=h,
        low=low,
        close=c,
        volume=v,
    )


# --------------------------------------------------------------- qualite


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (candle(low=0), "prix_negatif_ou_nul"),
        (candle(o=-1), "prix_negatif_ou_nul"),
        (candle(v=-1), "volume_negatif"),
        (candle(h=98, low=99), "high_inferieur_a_low"),
        (candle(c=103), "ouverture_ou_cloture_hors_bornes"),
        (candle(o=98), "ouverture_ou_cloture_hors_bornes"),
    ],
)
def test_bougie_invalide(bad: Candle, reason: str) -> None:
    assert market.rejection_reason(bad) == reason


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("field", ["open", "high", "low", "close", "volume"])
def test_bougie_avec_une_valeur_non_finie(field: str, value: float) -> None:
    """NaN rend toute comparaison fausse, et l'infini passe pour un tres grand prix : sans
    controle a part, volume et plus haut entraient en base, puis dans tous les calculs (#371)."""
    bad = candle()
    setattr(bad, field, value)
    assert market.rejection_reason(bad) == "valeur_non_finie"


def test_bougie_valide() -> None:
    assert market.rejection_reason(candle()) is None


def test_nettoyage_garde_les_valides_et_un_vrai_krach() -> None:
    rows = [
        candle(hour=0),
        candle(o=40, h=45, low=30, c=35, hour=1),  # -65 % : mouvement reel, garde
        candle(v=-1, hour=2),  # volume negatif
        candle(hour=3),
    ]
    kept = market.keep_valid_candles(rows)
    assert [as_utc(c.ts).hour for c in kept] == [0, 1, 3]


def test_collecte_rejette_une_bougie_fausse(session: Session) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["startTime"])
        t = start - start % HOUR_MS
        rows = [
            [t, "100", "102", "99", "101", "1", t + HOUR_MS - 1],
            [t + HOUR_MS, "100", "90", "99", "101", "1", t + 2 * HOUR_MS - 1],  # high < low
        ]
        return httpx.Response(200, json=rows)

    client = httpx.Client(base_url="https://b.test", transport=httpx.MockTransport(handler))
    written = market.collect_symbol(session, client, "BTCEUR", "1h", NOW, backfill_days=1)
    assert written == 1


# --------------------------------------------------------------- trous


def test_trous_detectes_et_recollectes(session: Session) -> None:
    calls: list[dict[str, Any]] = []
    client = fake_binance(calls)
    market.collect_symbol(session, client, "BTCEUR", "1h", NOW, backfill_days=1)
    assert count(session) == 24
    # Coupure : 3 bougies manquent au milieu, 1 autre plus loin.
    missing = [T0 + timedelta(hours=h) for h in (3, 4, 5, 9)]
    session.exec(delete(Candle).where(Candle.ts.in_(missing)))  # type: ignore[attr-defined]
    session.commit()
    since = NOW - timedelta(days=1)
    gaps = market.find_gaps(session, "BTCEUR", "1h", since)
    assert gaps == [(missing[0], missing[2]), (missing[3], missing[3])]

    calls.clear()
    written = market.collect_symbol(session, client, "BTCEUR", "1h", NOW, backfill_days=1)
    assert written == 4
    assert count(session) == 24
    assert market.find_gaps(session, "BTCEUR", "1h", since) == []
    # Chaque trou est demande avec sa fin : pas de page entiere rechargee.
    gap_calls = [c for c in calls if "endTime" in c]
    assert [int(c["endTime"]) for c in gap_calls] == [
        market.to_ms(missing[2]),
        market.to_ms(missing[3]),
    ]


def test_trous_bornes_par_passage(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(market, "MAX_GAPS", 1)
    client = fake_binance([])
    market.collect_symbol(session, client, "BTCEUR", "1h", NOW, backfill_days=1)
    missing = [T0 + timedelta(hours=h) for h in (2, 6)]
    session.exec(delete(Candle).where(Candle.ts.in_(missing)))  # type: ignore[attr-defined]
    session.commit()
    assert market.collect_symbol(session, client, "BTCEUR", "1h", NOW, backfill_days=1) == 1
    assert market.collect_symbol(session, client, "BTCEUR", "1h", NOW, backfill_days=1) == 1


def test_trou_recent_recolle_malgre_un_trou_ancien_permanent(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Regle : quand il y a plus de trous que MAX_GAPS, les plus recents passent
    # d'abord. Un trou ancien que Binance ne comble jamais (maintenance) ne doit
    # pas empecher de recoller un trou recent, celui que l'analyse lit.
    monkeypatch.setattr(market, "MAX_GAPS", 1)
    market.collect_symbol(session, fake_binance([]), "BTCEUR", "1h", NOW, backfill_days=1)
    ancien, recent = T0 + timedelta(hours=2), T0 + timedelta(hours=9)
    session.exec(delete(Candle).where(Candle.ts.in_([ancien, recent])))  # type: ignore[attr-defined]
    session.commit()
    binance = fake_binance([])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("endTime") == str(market.to_ms(ancien)):
            return httpx.Response(200, json=[])  # trou que la source ne comble pas
        return binance.get(request.url.path, params=request.url.params)

    client = httpx.Client(base_url="https://b.test", transport=httpx.MockTransport(handler))
    since = NOW - timedelta(days=1)
    assert market.collect_symbol(session, client, "BTCEUR", "1h", NOW, backfill_days=1) == 1
    assert market.find_gaps(session, "BTCEUR", "1h", since) == [(ancien, ancien)]


def test_pas_de_trou_avant_la_premiere_bougie(session: Session) -> None:
    market.upsert_candles(session, [candle(hour=10), candle(hour=11)])
    assert market.find_gaps(session, "BTCEUR", "1h", T0) == []


def count(session: Session) -> int:
    return len(session.exec(select(Candle)).all())


# --------------------------------------------------------------- echecs


def flaky(responses: list[httpx.Response | Exception]) -> tuple[httpx.Client, list[int]]:
    """Client qui rend les reponses dans l'ordre ; compte les appels."""
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        item = responses[len(calls) - 1]
        if isinstance(item, Exception):
            raise item
        return item

    return httpx.Client(base_url="https://b.test", transport=httpx.MockTransport(handler)), calls


ROWS = [[0, "1", "2", "0.5", "1.5", "10", HOUR_MS - 1]]


def test_relance_apres_erreur_reseau_et_serveur(recorded_sleeps: list[float]) -> None:
    client, calls = flaky(
        [httpx.ConnectError("coupure"), httpx.Response(503), httpx.Response(200, json=ROWS)]
    )
    assert market.fetch_klines(client, "BTCEUR", "1h", T0) == ROWS
    assert len(calls) == 3
    assert recorded_sleeps == [1.0, 2.0]


def test_limite_d_appels_respecte_retry_after(recorded_sleeps: list[float]) -> None:
    client, _ = flaky(
        [
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(429, headers={"Retry-After": "3600"}),
            httpx.Response(200, json=ROWS),
        ]
    )
    market.fetch_klines(client, "BTCEUR", "1h", T0)
    assert recorded_sleeps == [7.0, market.MAX_RETRY_AFTER]


def test_abandon_apres_le_dernier_essai() -> None:
    client, calls = flaky([httpx.Response(502)] * 3)
    with pytest.raises(httpx.HTTPStatusError):
        market.fetch_klines(client, "BTCEUR", "1h", T0)
    assert len(calls) == 3

    client, calls = flaky([httpx.ReadTimeout("lent")] * 3)
    with pytest.raises(httpx.ReadTimeout):
        market.fetch_klines(client, "BTCEUR", "1h", T0)
    assert len(calls) == 3


def test_symbole_inconnu_non_relance(recorded_sleeps: list[float]) -> None:
    client, calls = flaky([httpx.Response(400, json={"code": -1121})])
    with pytest.raises(httpx.HTTPStatusError):
        market.fetch_klines(client, "INCONNU", "1h", T0)
    assert (len(calls), recorded_sleeps) == (1, [])


def test_collecte_reprend_au_passage_suivant(session: Session) -> None:
    down, _ = flaky([httpx.Response(503)] * 3)
    with pytest.raises(httpx.HTTPStatusError):
        market.collect_symbol(session, down, "BTCEUR", "1h", NOW, backfill_days=1)
    assert market.collect_symbol(session, fake_binance([]), "BTCEUR", "1h", NOW, 1) == 24


# --------------------------------------------------------------- actifs


def asset(symbol: str, **kw: Any) -> Asset:
    return Asset(symbol=symbol, base=symbol[:3], quote="EUR", name=symbol, **kw)


def test_table_des_actifs(session: Session) -> None:
    session.add(asset("BTCEUR"))
    session.commit()
    stored = session.exec(select(Asset)).one()
    assert (stored.type, stored.source, stored.is_active) == ("crypto", "binance", True)
    assert stored.created_at is not None


def test_symbole_unique(session: Session) -> None:
    session.add(asset("BTCEUR"))
    session.commit()
    session.add(asset("BTCEUR"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_seuls_les_actifs_actifs_de_la_source_sont_collectes(session: Session) -> None:
    session.add(asset("SOLEUR"))
    session.add(asset("BTCEUR"))
    session.add(asset("ETHEUR", is_active=False))
    session.add(asset("AAPL", source="autre"))
    session.commit()
    assert market.active_symbols(session) == ["BTCEUR", "SOLEUR"]
