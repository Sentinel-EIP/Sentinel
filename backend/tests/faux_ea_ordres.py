"""Ce que l'Expert Advisor fait d'un ordre (docs/PONT-MT5.md, parties 5 et 6) : ses propres
garde-fous, la conversion en lots, l'envoi au courtier, puis le resultat."""

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tests.faux_ea import FakeEA, Symbol

MAX_ORDERS_PER_MINUTE = 5


def to_lots(quantity: float, symbol: "Symbol") -> float:
    """Vers le bas, jamais au plus proche. La marge : 0.29 / 0.01 vaut 28.999..."""
    steps = math.floor(quantity / symbol.contract_size / symbol.volume_step + 1e-9)
    return round(steps * symbol.volume_step, 8)


@dataclass
class OrderDesk:
    """Les ordres recus par un EA. `treated` est son fichier : il survit a un redemarrage."""

    treated: list[str] = field(default_factory=list)
    results: dict[str, dict[str, Any]] = field(default_factory=dict)  # pas encore acquittes
    sent_at: list[datetime] = field(default_factory=list)
    broker_refusal: tuple[int, str] | None = None  # (retcode, reason) du prochain ordre
    silent: bool = False  # l'ordre est recu, mais l'EA n'en donne aucune nouvelle

    def receive(self, ea: "FakeEA", order: dict[str, Any], server_time: str, now: datetime) -> None:
        order_id = str(order["client_order_id"])
        if order_id in self.treated:
            return
        self.treated.append(order_id)
        if not self.silent:
            self.results[order_id] = self._execute(ea, order, server_time, now)

    def _execute(
        self, ea: "FakeEA", order: dict[str, Any], server_time: str, now: datetime
    ) -> dict[str, Any]:
        symbol = ea.symbols.get(order["broker_symbol"])
        lots = to_lots(order["quantity"], symbol) if symbol else 0
        guard = self._guard(ea, order, server_time, lots, symbol, now)
        if guard:
            return _rejected(order, now, "sentinel", guard)
        if symbol is None:
            return _rejected(order, now, "broker", "unknown_symbol")
        if lots < symbol.volume_min:
            return _rejected(order, now, "broker", "invalid_volume")
        self.sent_at.append(now)
        if self.broker_refusal:
            retcode, reason = self.broker_refusal
            return _rejected(order, now, "broker", reason, retcode)
        position_id = ea.open(
            lots,
            order["side"],
            order["broker_symbol"],
            order["stop_price"],
            order["target_price"],
            at=now,
            from_sentinel=True,
        )
        return _answer(order, now, "filled") | {
            "order_id": ea.new_id(),
            "position_id": position_id,
            "price": ea.positions[position_id].entry_price,
            "quantity": round(lots * symbol.contract_size, 8),
            "retcode": 10009,
        }

    def _guard(
        self,
        ea: "FakeEA",
        order: dict[str, Any],
        server_time: str,
        lots: float,
        symbol: "Symbol | None",
        now: datetime,
    ) -> str | None:
        if order["expires_at"] <= server_time:
            return "order_expired"
        if ea.account_type != "demo":
            return "real_account"
        if symbol and lots > symbol.volume_max:
            return "invalid_volume"
        recent = [at for at in self.sent_at if now - at < timedelta(minutes=1)]
        return "too_many_orders" if len(recent) >= MAX_ORDERS_PER_MINUTE else None


def _answer(order: dict[str, Any], now: datetime, status: str) -> dict[str, Any]:
    empty = ("order_id", "position_id", "price", "quantity", "rejected_by", "reason", "message")
    return dict.fromkeys(empty) | {
        "client_order_id": order["client_order_id"],
        "status": status,
        "ts": now.isoformat(),
        "retcode": None,
    }


def _rejected(
    order: dict[str, Any], now: datetime, by: str, reason: str, retcode: int | None = None
) -> dict[str, Any]:
    return _answer(order, now, "rejected") | {
        "rejected_by": by,
        "reason": reason,
        "retcode": retcode,
    }
