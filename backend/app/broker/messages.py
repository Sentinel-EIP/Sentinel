"""Messages echanges avec l'Expert Advisor (docs/PONT-MT5.md). Tous les champs sont
obligatoires, `null` compris : un oubli de l'EA se voit tout de suite."""

from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.core.errors import ApiError
from app.risk.check import Side

PROTOCOL_VERSION = 1
POLL_INTERVAL_MS = 1000
# Bornes d'un message : ensemble, elles tiennent dans les 256 Ko de nginx.
MAX_POSITIONS, MAX_CLOSURES, MAX_SYMBOLS = 300, 100, 500
MIN_PRICE, MAX_PRICE = 1e-8, 1e9


def _as_stored(value: float) -> float:
    return round(value, 8)  # la base garde 8 decimales


Ticket = Annotated[int, Field(ge=1, le=2**63 - 1)]
# Chaque courtier choisit ses noms : « EURUSD+ », « S&P500 », « Volatility 75 Index »...
BrokerSymbol = Annotated[
    str, StringConstraints(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f\x7f]+$")
]
Price = Annotated[
    float, Field(ge=MIN_PRICE, le=MAX_PRICE, allow_inf_nan=False), AfterValidator(_as_stored)
]
Quantity = Annotated[
    float, Field(ge=1e-8, le=1e11, allow_inf_nan=False), AfterValidator(_as_stored)
]
# Un nombre fini, bon ou mauvais : la ligne est ignoree s'il ne peut pas servir.
AnyNumber = Annotated[float, Field(allow_inf_nan=False)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]{2,8}$")]
# Solde, gain ou perte : negatif possible (un compte peut finir a decouvert).
Money = Annotated[float, Field(ge=-1e11, le=1e11, allow_inf_nan=False), AfterValidator(_as_stored)]


class StrictModel(BaseModel):
    """Un champ inconnu est refuse (422) : une faute de frappe dans « stop_price » compterait
    sinon une position comme sans stop, sans que personne le voie."""

    model_config = ConfigDict(extra="forbid")


class BridgeIn(StrictModel):
    """Un message de l'EA."""

    protocol_version: Literal[1]

    @model_validator(mode="before")
    @classmethod
    def _known_version(cls, data: Any) -> Any:
        """Avant les autres champs : un pont d'une autre version aurait sinon une 422, qui ne
        lui dit pas de se mettre a jour."""
        version = data.get("protocol_version") if isinstance(data, dict) else None
        if isinstance(version, int) and version != PROTOCOL_VERSION:
            raise ApiError(
                426,
                "upgrade_required",
                f"Version {version} du pont non prise en charge : mettez a jour Sentinel Bridge",
            )
        return data


class PairIn(BridgeIn):
    code: str = Field(min_length=1, max_length=32, examples=["K7QF-2M9X"])


class PairOut(BaseModel):
    token: str
    poll_interval_ms: int = POLL_INTERVAL_MS


class AccountIn(StrictModel):
    mode: Literal["real"]  # « passe par MT5 » : `account_type` dit si l'argent est reel
    currency: Currency
    balance: Money
    equity: Money
    ts: AwareDatetime
    account_ref: str = Field(pattern=r"^[0-9a-f]{64}$")
    account_type: Literal["demo", "real", "contest"]
    margin_mode: Literal["hedging", "netting"]
    trade_allowed: bool


class _PositionIn(StrictModel):
    position_id: Ticket
    symbol: str = Field(max_length=64)  # non utilise : la correspondance part de broker_symbol
    broker_symbol: BrokerSymbol
    side: Side
    quantity: Quantity
    mode: Literal["real"]
    entry_price: Price
    opened_at: AwareDatetime
    stop_price: Price | None
    target_price: Price | None
    currency: str
    from_sentinel: bool


class OpenPositionIn(_PositionIn):
    closed_at: None
    exit_price: None
    close_reason: None
    pnl: None


class ClosedPositionIn(_PositionIn):
    """Une fermeture, complete ou partielle : `quantity` est la quantite fermee."""

    close_id: Ticket
    closed_at: AwareDatetime
    exit_price: Price
    close_reason: Literal["stop_loss", "take_profit", "manual", "stop_out"]
    pnl: Money


class QuoteIn(StrictModel):
    broker_symbol: BrokerSymbol
    bid: AnyNumber
    ask: AnyNumber
    # Ce que vaut 1 unite de la devise de cotation, en devise du compte.
    account_rate: AnyNumber
    ts: AwareDatetime

    def usable(self) -> bool:
        """MT5 donne 0 tant qu'un actif n'a pas recu de prix."""
        prices = (self.bid, self.ask)
        return all(MIN_PRICE <= p <= MAX_PRICE for p in prices) and 0 < self.account_rate <= 1e9


class SymbolIn(StrictModel):
    """Volumes en lots, tels que MT5 les donne."""

    broker_symbol: BrokerSymbol
    contract_size: AnyNumber
    volume_min: AnyNumber
    volume_max: AnyNumber
    volume_step: AnyNumber
    digits: int

    def usable(self) -> bool:
        volumes = (self.contract_size, self.volume_min, self.volume_max, self.volume_step)
        return all(0 < v <= 1e9 for v in volumes) and 0 <= self.digits <= 12


class SyncIn(BridgeIn):
    instance_id: str = Field(min_length=1, max_length=64)
    account: AccountIn
    closed_since: AwareDatetime | None
    positions: list[OpenPositionIn] = Field(max_length=MAX_POSITIONS)
    closed_positions: list[ClosedPositionIn] = Field(max_length=MAX_CLOSURES)
    quotes: list[QuoteIn] = Field(max_length=MAX_SYMBOLS)
    symbols: list[SymbolIn] | None = Field(max_length=MAX_SYMBOLS)
    # Aucun ordre ne part encore : un resultat serait celui d'un autre serveur.
    results: list[Any] = Field(max_length=0)

    @model_validator(mode="after")
    def _coherent(self) -> Self:
        if len({p.position_id for p in self.positions}) != len(self.positions):
            raise ValueError("la meme position est envoyee deux fois")
        positions = (*self.positions, *self.closed_positions)
        if any(p.currency != self.account.currency for p in positions):
            raise ValueError("`currency` d'une position est la devise du compte")
        # Un seul actif sans prix ne doit pas couper tout le pont. Une position sur cet actif
        # reste, elle, et sans son prix aucun verdict n'est rendu.
        self.quotes = [q for q in self.quotes if q.usable()]
        self.symbols = self.symbols and [s for s in self.symbols if s.usable()]
        return self


class SyncOut(BaseModel):
    server_time: datetime
    poll_interval_ms: int = POLL_INTERVAL_MS
    closed_since: datetime
    send_symbols: bool
    acked_results: list[str] = []
    orders: list[Any] = []
