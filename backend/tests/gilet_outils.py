"""Outils des tests du gilet : un flux de prix factice et des positions deja prises."""

from datetime import UTC, datetime, timedelta
from typing import Any

import fakeredis
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.feed import bus
from app.models import Asset, Position, User
from app.risk.limits import day_start

BTC, ETH = "BTCUSDC", "ETHUSDC"
# 1 unite a 1 000, stop a 950 : 50 en jeu, 0,5 % d'un capital de 10 000.
SAFE_ORDER_BODY: dict[str, Any] = {"symbol": BTC, "side": "long", "quantity": 1, "stop_price": 950}


class FakeFeed:
    """Ce que le service feed ecrit dans Redis."""

    def __init__(self, redis: fakeredis.FakeRedis) -> None:
        self.redis = redis
        self.go_online()

    def go_online(self) -> None:
        self.redis.set(bus.FEED_KEY, "binance")

    def go_offline(self) -> None:
        self.redis.delete(bus.FEED_KEY)

    def set_price(self, symbol: str, value: float, age: float = 0) -> None:
        ts = datetime.now(UTC) - timedelta(seconds=age)
        price = bus.Price(symbol=symbol, price=value, ts=ts, source="binance")
        self.redis.set(bus.last_price_key(symbol), price.model_dump_json())


def yesterday() -> datetime:
    """Une seconde avant minuit a Paris."""
    return day_start(datetime.now(UTC)) - timedelta(seconds=1)


def seed_position(engine: Engine, email: str = "alice@example.com", **changes: object) -> int:
    """Une position deja prise, ecrite directement en base. Ouverte maintenant par defaut."""
    now = datetime.now(UTC)
    with Session(engine) as s:
        user_id = s.exec(select(User.id).where(User.email == email)).one()
        fields: dict[str, object] = {
            "user_id": user_id,
            "symbol": BTC,
            "side": "long",
            "quantity": 1,
            "entry_price": 1_000,
            "stop_price": 950,
            "opened_at": now,
        }
        if "exit_price" in changes:
            fields |= {"status": "closed", "closed_at": now, "close_reason": "manual"}
        position = Position.model_validate(fields | changes)
        s.add(position)
        s.commit()
        assert position.id is not None
        return position.id


def set_asset_active(engine: Engine, symbol: str, active: bool = False) -> None:
    with Session(engine) as s:
        s.exec(select(Asset).where(Asset.symbol == symbol)).one().is_active = active
        s.commit()


def error_code(response: Any) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def declare_capital(client: TestClient, capital: float = 10_000) -> None:
    assert client.put("/portfolio/account", json={"capital": capital}).status_code == 200
