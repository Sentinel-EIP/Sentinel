"""Outils des tests du gilet sur MT5 : controler un ordre, lire les limites, perdre, changer
l'heure."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

import app.broker.sync
import tests.faux_ea
from app.api.routes import bridge, mt5, mt5_gilet
from tests.faux_ea import BTCUSD, FakeEA

# 1 unite a 1 000, stop a 950 : 50 en jeu, 0,5 % de 10 000.
SAFE: dict[str, Any] = {"broker_symbol": BTCUSD, "side": "long", "quantity": 1, "stop_price": 950}


def check(client: TestClient, **changes: Any) -> dict[str, Any]:
    r = client.post("/mt5/check", json=SAFE | changes)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def blocked_by(client: TestClient, **changes: Any) -> list[str]:
    return [v["kind"] for v in check(client, **changes)["violations"]]


def limits(client: TestClient) -> dict[str, Any]:
    r = client.get("/mt5/limits")
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def rule(client: TestClient, kind: str) -> dict[str, Any]:
    [found] = [r for r in limits(client)["rules"] if r["kind"] == kind]
    return dict(found)


def lose(ea: FakeEA, amount: float, at: datetime | None = None) -> None:
    """Une position fermee avec cette perte, sans changer le prix ensuite."""
    ea.set_price(1_000)
    pid = ea.open(at=at)
    ea.set_price(1_000 - amount)
    ea.close(pid, at=at)
    ea.set_price(1_000)


class Clock(datetime):
    """L'heure du serveur, reglable."""

    current = datetime.now(UTC)

    @classmethod
    def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
        return cls.current


def travel(monkeypatch: pytest.MonkeyPatch, now: datetime) -> None:
    """Regle l'heure du serveur et du faux MetaTrader."""
    Clock.current = now
    for module in (bridge, mt5, mt5_gilet, app.broker.sync, tests.faux_ea):
        monkeypatch.setattr(module, "datetime", Clock)
