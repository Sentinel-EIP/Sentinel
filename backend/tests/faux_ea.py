"""Un faux MetaTrader : un compte chez un courtier et l'Expert Advisor « Sentinel Bridge », qui
suivent docs/PONT-MT5.md. Le meme sert aux tests et a un vrai serveur : `client` est un client
httpx."""

import hashlib
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any
from uuid import uuid4

import httpx

from tests.faux_ea_ordres import OrderDesk

BTCUSD, EURUSD = "BTCUSD.m", "EURUSD.m"
# Au-dela de 32 bits, et jamais deux fois le meme, comme chez un vrai courtier.
_IDS = count(5_000_000_001)


@dataclass
class Symbol:
    """Un actif du courtier. `rate` : la devise de cotation, en devise du compte."""

    bid: float
    ask: float
    contract_size: float = 1.0
    volume_min: float = 0.01
    volume_max: float = 10.0
    volume_step: float = 0.01
    rate: float = 1.0
    quote_age: float = 0  # secondes


@dataclass
class BrokerPosition:
    """Une position chez le courtier, en lots."""

    position_id: int
    name: str
    side: str
    lots: float
    entry_price: float
    stop: float | None
    target: float | None
    opened_at: datetime
    from_sentinel: bool = False


@dataclass
class FakeEA:
    client: httpx.Client
    token: str
    login: str = "1234567@Demo-Server"
    currency: str = "USD"
    balance: float = 10_000
    account_type: str = "demo"
    margin_mode: str = "hedging"
    trade_allowed: bool = True
    symbols: dict[str, Symbol] = field(
        default_factory=lambda: {
            BTCUSD: Symbol(bid=1_000, ask=1_000),
            EURUSD: Symbol(bid=1.1, ask=1.1, contract_size=100_000),
        }
    )
    positions: dict[int, BrokerPosition] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)
    instance_id: str = field(default_factory=lambda: uuid4().hex[:12])
    closed_since: str | None = None
    accepted: set[int] = field(default_factory=set)  # fermetures deja recues par le serveur
    send_symbols: bool = True
    desk: OrderDesk = field(default_factory=OrderDesk)

    # ------------------------------------------------------------ chez le courtier
    def new_id(self) -> int:
        return next(_IDS)

    def open(
        self,
        lots: float = 1,
        side: str = "long",
        name: str = BTCUSD,
        stop: float | None = None,
        target: float | None = None,
        at: datetime | None = None,
        from_sentinel: bool = False,
    ) -> int:
        symbol, pid = self.symbols[name], self.new_id()
        price = symbol.ask if side == "long" else symbol.bid
        self.positions[pid] = BrokerPosition(
            pid, name, side, lots, price, stop, target, at or datetime.now(UTC), from_sentinel
        )
        return pid

    def close(
        self,
        pid: int,
        lots: float | None = None,
        reason: str = "manual",
        at: datetime | None = None,
    ) -> int:
        """Ferme la position, ou `lots` seulement. Le solde bouge, comme chez le courtier."""
        p = self.positions[pid]
        closed_lots = p.lots if lots is None else lots
        symbol = self.symbols[p.name]
        price = symbol.bid if p.side == "long" else symbol.ask
        gap = price - p.entry_price if p.side == "long" else p.entry_price - price
        pnl = round(gap * closed_lots * symbol.contract_size * symbol.rate, 2)
        self.balance += pnl
        close_id = self.new_id()
        closed = {
            "close_id": close_id,
            "closed_at": (at or datetime.now(UTC)).isoformat(),
            "exit_price": price,
            "close_reason": reason,
            "pnl": pnl,
        }
        self.history.append(self._as_message(replace(p, lots=closed_lots)) | closed)
        if closed_lots >= p.lots:
            del self.positions[pid]
        else:
            p.lots -= closed_lots
        return close_id

    def set_price(self, value: float, spread: float = 0, name: str = BTCUSD) -> None:
        self.symbols[name].bid, self.symbols[name].ask = value, value + spread

    def restart(self) -> None:
        """MetaTrader redemarre, ou le trader change l'unite de temps du graphique."""
        self.instance_id, self.closed_since, self.send_symbols = uuid4().hex[:12], None, True
        self.accepted.clear()

    # ------------------------------------------------------------ l'Expert Advisor
    def _as_message(self, p: BrokerPosition) -> dict[str, Any]:
        return {
            "position_id": p.position_id,
            "symbol": p.name.split(".")[0],
            "broker_symbol": p.name,
            "side": p.side,
            "quantity": round(p.lots * self.symbols[p.name].contract_size, 8),
            "mode": "real",
            "entry_price": p.entry_price,
            "opened_at": p.opened_at.isoformat(),
            "stop_price": p.stop,
            "target_price": p.target,
            "closed_at": None,
            "exit_price": None,
            "close_reason": None,
            "pnl": None,
            "currency": self.currency,
            "from_sentinel": p.from_sentinel,
        }

    def _closed(self) -> list[dict[str, Any]]:
        if self.closed_since is None:
            return []
        since = datetime.fromisoformat(self.closed_since)
        found = [
            c
            for c in self.history
            if datetime.fromisoformat(c["closed_at"]) >= since
            and c["close_id"] not in self.accepted
        ]
        return sorted(found, key=lambda c: str(c["closed_at"]))[:100]

    def message(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        return {
            "protocol_version": 1,
            "instance_id": self.instance_id,
            "account": {
                "mode": "real",
                "currency": self.currency,
                "balance": round(self.balance, 2),
                "equity": round(self.balance, 2),
                "ts": now.isoformat(),
                "account_ref": hashlib.sha256(self.login.encode()).hexdigest(),
                "account_type": self.account_type,
                "margin_mode": self.margin_mode,
                "trade_allowed": self.trade_allowed,
            },
            "closed_since": self.closed_since,
            "positions": [self._as_message(p) for p in self.positions.values()],
            "closed_positions": self._closed(),
            "quotes": [
                {
                    "broker_symbol": name,
                    "bid": s.bid,
                    "ask": s.ask,
                    "account_rate": s.rate,
                    "ts": (now - timedelta(seconds=s.quote_age)).isoformat(),
                }
                for name, s in self.symbols.items()
            ],
            "symbols": self._symbols() if self.send_symbols else None,
            "results": list(self.desk.results.values())[:20],
        }

    def _symbols(self) -> list[dict[str, Any]]:
        return [
            {
                "broker_symbol": name,
                "contract_size": s.contract_size,
                "volume_min": s.volume_min,
                "volume_max": s.volume_max,
                "volume_step": s.volume_step,
                "digits": 2,
            }
            for name, s in self.symbols.items()
        ]

    def send(self, message: dict[str, Any]) -> httpx.Response:
        """Le jeton seul : l'EA n'a pas les cookies du navigateur."""
        headers = {"Authorization": f"Bearer {self.token}"}
        return self.client.post("/bridge/sync", json=message, headers=headers)

    def sync(self) -> dict[str, Any]:
        """Un cycle qui doit marcher."""
        message = self.message()
        r = self.send(message)
        assert r.status_code == 200, r.text
        answer: dict[str, Any] = r.json()
        self.accepted |= {c["close_id"] for c in message["closed_positions"]}
        self.closed_since, self.send_symbols = answer["closed_since"], answer["send_symbols"]
        for order_id in answer["acked_results"]:
            self.desk.results.pop(order_id, None)
        for order in answer["orders"]:
            self.desk.receive(self, order, answer["server_time"], datetime.now(UTC))
        return answer

    def start(self) -> "FakeEA":
        """Les deux premiers cycles : le deuxieme envoie l'historique de la semaine."""
        self.sync()
        self.sync()
        return self


def pair(client: httpx.Client, **account: Any) -> FakeEA:
    """Relie un faux MetaTrader au compte connecte dans `client`."""
    code = client.post("/mt5/pairing-code").json()["code"]
    r = client.post("/bridge/pair", json={"protocol_version": 1, "code": code})
    assert r.status_code == 200, r.text
    return FakeEA(client, r.json()["token"], **account)
