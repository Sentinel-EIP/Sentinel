"""Passage de collecte (worker.collect_candles) face aux refus de Binance.

Un symbole en erreur n'empeche pas les autres, sauf si Binance refuse le
serveur lui-meme (IP bannie, pays refuse, limite d'appels qui persiste) : le
passage s'arrete alors. Le code HTTP de chaque echec est journalise.
"""

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import Engine
from sqlmodel import Session

from app import worker
from app.models import Asset
from app.services import market
from tests.test_collect import _FixedNow, fake_binance

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    """Les relances (429, 503, coupure) n'attendent pas pendant les tests."""
    monkeypatch.setattr(market.time, "sleep", lambda _: None)


class Journal:
    """Remplace worker.log : garde (niveau, evenement, champs)."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, str, dict[str, Any]]] = []

    def __getattr__(self, level: str) -> Callable[..., None]:
        def record(event: str, **fields: Any) -> None:
            self.lines.append((level, event, fields))

        return record


def run_pass(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, symbols: list[str], handler: Handler
) -> tuple[dict[str, int], list[str], Journal]:
    """Lance un passage sur ces actifs, en 1h sur 1 jour, contre `handler`.
    Renvoie (resultat, symboles demandes a Binance, journal)."""
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "engine", engine)
    with Session(engine) as s:
        for symbol in symbols:
            s.add(Asset(symbol=symbol, base=symbol[:3], quote="EUR", name=symbol))
        s.commit()
    monkeypatch.setattr(worker.settings, "MARKET_TIMEFRAMES", "1h")
    monkeypatch.setattr(worker.settings, "MARKET_BACKFILL_DAYS", 1)
    asked: list[str] = []

    def recording(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params["symbol"])
        return handler(request)

    client = httpx.Client(base_url="https://b.test", transport=httpx.MockTransport(recording))
    monkeypatch.setattr(worker.httpx, "Client", lambda **_: client)
    monkeypatch.setattr(worker, "datetime", _FixedNow)
    journal = Journal()
    monkeypatch.setattr(worker, "log", journal)
    return worker.collect_candles.run(), asked, journal


def binance_sauf(symbol: str, status: int) -> Handler:
    """Binance factice qui repond `status` pour ce symbole, normalement sinon.
    A appeler avant run_pass, qui remplace httpx.Client."""
    binance = fake_binance([])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["symbol"] == symbol:
            return httpx.Response(status)
        return binance.get(request.url.path, params=request.url.params)

    return handler


@pytest.mark.parametrize(
    ("status", "appels"),
    [(418, 1), (451, 1), (429, 3)],
    ids=["ip-bannie", "pays-refuse", "limite-persistante"],
)
def test_passage_arrete_quand_binance_refuse_le_serveur(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, status: int, appels: int
) -> None:
    # Regle : 418 (IP bannie), 451 (pays refuse) ou 429 encore la apres les
    # relances : le passage s'arrete. Continuer d'appeler Binance pour les autres
    # symboles allongerait un bannissement (et un 429 ignore mene au 418).
    result, asked, journal = run_pass(
        engine, monkeypatch, ["BTCEUR", "ETHEUR"], lambda _: httpx.Response(status)
    )
    assert result == {"BTCEUR:1h": -1}
    assert asked == ["BTCEUR"] * appels  # ETHEUR n'est jamais demande
    assert ("error", "market.collect_stopped", {"key": "BTCEUR:1h", "status": status}) in (
        journal.lines
    )


@pytest.mark.parametrize("status", [400, 503], ids=["symbole-inconnu", "serveur-en-panne"])
def test_erreur_d_un_symbole_n_arrete_pas_le_passage(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    # Regle : une erreur propre a un symbole (inconnu de Binance, panne
    # passagere) ne prive pas les autres symboles de leur collecte.
    result, _, journal = run_pass(
        engine, monkeypatch, ["AAAEUR", "BTCEUR"], binance_sauf("AAAEUR", status)
    )
    assert result == {"AAAEUR:1h": -1, "BTCEUR:1h": 24}
    assert not [line for line in journal.lines if line[1] == "market.collect_stopped"]


def test_code_http_de_l_echec_journalise(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    # Regle : le journal dit pourquoi Binance a refuse (code HTTP), pas seulement
    # le type d'erreur : un 400 (symbole inconnu) et un 503 (panne) ne se
    # traitent pas pareil.
    _, _, journal = run_pass(engine, monkeypatch, ["AAAEUR"], binance_sauf("AAAEUR", 400))
    failed = [f for _, event, f in journal.lines if event == "market.collect_failed"]
    assert failed == [{"key": "AAAEUR:1h", "error": "HTTPStatusError", "status": 400}]


def test_erreur_sans_reponse_http_journalisee_sans_code(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Cas limite : coupure reseau, aucune reponse de Binance, donc aucun code.
    # Le passage continue (ce n'est pas un refus du serveur).
    binance = fake_binance([])  # cree avant run_pass, qui remplace httpx.Client

    def coupure(request: httpx.Request) -> httpx.Response:
        if request.url.params["symbol"] == "AAAEUR":
            raise httpx.ConnectError("coupure")
        return binance.get(request.url.path, params=request.url.params)

    result, _, journal = run_pass(engine, monkeypatch, ["AAAEUR", "BTCEUR"], coupure)
    assert result == {"AAAEUR:1h": -1, "BTCEUR:1h": 24}
    failed = [f for _, event, f in journal.lines if event == "market.collect_failed"]
    assert failed == [{"key": "AAAEUR:1h", "error": "ConnectError", "status": None}]
