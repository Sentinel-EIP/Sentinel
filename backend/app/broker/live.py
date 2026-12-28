"""Ce que MetaTrader vient de dire, garde dans Redis (docs/PONT-MT5.md, parties 4 et 8). Le
solde et les prix changent chaque seconde : les ecrire en base ne servirait a rien."""

from datetime import timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, TypeAdapter, ValidationError
from redis import Redis

from app.broker.messages import QuoteIn, SymbolIn
from app.core.logging import log

# Au-dela, MetaTrader est considere comme deconnecte.
SIGNAL_LOST_AFTER = timedelta(seconds=10)
# Le dernier etat connu reste affichable une journee.
KEEP_FOR = timedelta(days=1)

_SYMBOLS = TypeAdapter(list[SymbolIn])


class LiveState(BaseModel):
    """Le dernier message d'un MetaTrader."""

    received_at: AwareDatetime
    sent_at: AwareDatetime  # heure du message, selon l'EA
    instance_id: str
    account_type: Literal["demo", "real", "contest"]
    margin_mode: Literal["hedging", "netting"]
    trade_allowed: bool
    currency: str
    balance: float
    equity: float
    # Toutes les fermetures de la semaine sont connues : la perte du jour est juste.
    history_complete: bool
    quotes: dict[str, QuoteIn]

    def connected(self, now: AwareDatetime) -> bool:
        return now - self.received_at <= SIGNAL_LOST_AFTER


def _state_key(user_id: int) -> str:
    return f"mt5:live:{user_id}"


def _symbols_key(user_id: int) -> str:
    return f"mt5:symbols:{user_id}"


def read_state(redis: Redis, user_id: int) -> LiveState | None:
    """None sans nouvelles depuis une journee, ou si l'etat vient d'une autre version de
    Sentinel : le message suivant de l'EA le remplace."""
    raw = redis.get(_state_key(user_id))
    if raw is None:
        return None
    try:
        return LiveState.model_validate_json(str(raw))
    except ValidationError:
        log.warning("mt5.state_unreadable", user_id=user_id)
        return None


def save_state(redis: Redis, user_id: int, state: LiveState) -> None:
    redis.set(_state_key(user_id), state.model_dump_json(), ex=KEEP_FOR)


def save_symbols(redis: Redis, user_id: int, symbols: list[SymbolIn]) -> None:
    redis.set(_symbols_key(user_id), _SYMBOLS.dump_json(symbols), ex=KEEP_FOR)


def read_symbols(redis: Redis, user_id: int) -> list[SymbolIn]:
    raw = redis.get(_symbols_key(user_id))
    return [] if raw is None else _SYMBOLS.validate_json(str(raw))


def symbols_known(redis: Redis, user_id: int) -> bool:
    return bool(redis.exists(_symbols_key(user_id)))


def forget(redis: Redis, user_id: int) -> None:
    """Un autre MetaTrader, ou plus aucun : rien de l'ancien ne doit rester affiche."""
    redis.delete(_state_key(user_id), _symbols_key(user_id))
