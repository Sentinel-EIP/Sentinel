"""Le gilet pare-balles applique a un trader : controler, ouvrir, fermer
(docs/API.md, 5.3 et 5.4). Les regles sont dans app.risk, en fonctions pures."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from pydantic_core import to_jsonable_python
from sqlmodel import Session, col, select

from app.core.config import get_settings
from app.core.errors import ApiError, invalid_field
from app.feed.bus import Price
from app.feed.latest import PriceReader
from app.models import Position, RiskCheck
from app.risk.check import (
    CheckResult,
    Decision,
    PositionPlan,
    Side,
    check_new_position,
    daily_loss_limit_used,
)
from app.risk.limits import LimitKind
from app.services import loss_block, portfolio
from app.services.amounts import same_amount
from app.services.market import active_symbols
from app.services.pricing import require_current_prices
from app.services.risk_rules import current_rules

# Montant maximal qu'une colonne Numeric(20, 8) peut garder : sans cette borne, le
# journal d'une position demesuree echouait en 500.
# PostgreSQL ne garde que 15 chiffres d'un nombre a virgule : juste sous 1 000 milliards, il
# arrondirait a 1 000 milliards, trop grand pour la colonne. D'ou l'unite de marge.
MAX_AMOUNT = 1e12 - 1

REFUSAL_MESSAGES = {
    Decision.BLOCK: "Position bloquee par vos limites",
    Decision.WARN: "Position au-dela de vos limites",
}


@dataclass(frozen=True)
class PositionRequest:
    """La position que le trader prepare, sans prix d'entree : c'est celui du moment."""

    symbol: str
    side: Side
    quantity: float
    stop_price: float | None = None
    target_price: float | None = None


@dataclass(frozen=True)
class Verdict:
    price: Price
    prices: Mapping[str, Price]  # ceux du calcul : l'actif demande et les positions ouvertes
    result: CheckResult
    # Une limite de perte bloque : a retenir jusqu'au bout (loss_block).
    must_record_loss_block: bool
    risk_limit_pct: float  # la limite de risque par trade en vigueur
    daily_loss_limit_used: float  # part de la limite de perte du jour consommee, 1 = atteinte

    def as_json(self) -> dict[str, Any]:
        return check_json(self.result, self.price.price, self.price.ts)


def check_json(result: CheckResult, entry_price: float, price_ts: datetime) -> dict[str, Any]:
    """Le controle, au format du contrat : reponse de /risk/check et `details` d'un refus."""
    return {
        "decision": result.decision,
        "entry_price": entry_price,
        "price_ts": price_ts,
        "amount_at_risk": result.amount_at_risk,
        "risk_pct": result.risk_pct,
        "reward_risk_ratio": result.reward_risk_ratio,
        "stop_issue": result.stop_issue,
        "violations": [v.__dict__ for v in result.violations],
    }


def refusal(check: dict[str, Any], messages: Mapping[Decision, str]) -> ApiError:
    """Le 409 du gilet : `risk_blocked`, ou `risk_warning` que le trader peut confirmer."""
    decision = check["decision"]
    code = "risk_blocked" if decision is Decision.BLOCK else "risk_warning"
    # Memes dates que /risk/check (« Z », pas « +00:00 »).
    details = to_jsonable_python(check)
    return ApiError(status.HTTP_409_CONFLICT, code, messages[decision], details)


def check_request(
    session: Session,
    user_id: int,
    request: PositionRequest,
    price_reader: PriceReader,
    now: datetime,
) -> Verdict:
    """Le verdict du gilet au prix du moment. N'ouvre rien et n'ecrit rien : l'appelant
    note un blocage par la perte (`must_record_loss_block`)."""
    account = portfolio.get_account(session, user_id)
    if account is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Declarez votre capital avant de prendre une position"
        )
    if request.symbol not in active_symbols(session, get_settings().FEED_PROVIDER):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"Pas de prix en direct pour {request.symbol}"
        )
    positions = portfolio.list_open_positions(session, user_id)
    # La perte latente compte dans la perte du jour : tous les prix doivent etre frais.
    symbols = {request.symbol, *(p.symbol for p in positions)}
    prices = require_current_prices(session, price_reader, symbols, now)
    price = prices[request.symbol]
    plan = PositionPlan(
        request.side, request.quantity, price.price, request.stop_price, request.target_price
    )
    losses = portfolio.unrealized_losses(positions, prices)
    periods = portfolio.period_state(session, account, losses, now)
    capital = portfolio.capital_at(account, now)
    rules = current_rules(session, user_id, now)
    exposed = portfolio.open_positions_value(positions, prices)
    result = check_new_position(plan, rules, periods, capital, now, exposed)
    if result.amount_at_risk >= MAX_AMOUNT:
        raise invalid_field("quantity", "Montant en jeu trop grand, reduisez la quantite")
    return Verdict(
        price,
        prices,
        result,
        must_record_loss_block=bool(loss_block.blocks_to_record(rules, periods, capital, now)),
        risk_limit_pct=rules[LimitKind.RISK_PER_TRADE].value,
        daily_loss_limit_used=daily_loss_limit_used(rules[LimitKind.DAILY_LOSS], periods, capital),
    )


def _journal(
    session: Session,
    user_id: int,
    request: PositionRequest,
    verdict: Verdict,
    ack: bool,
    now: datetime,
) -> RiskCheck:
    result = verdict.result
    entry = RiskCheck(
        user_id=user_id,
        **request.__dict__,
        entry_price=verdict.price.price,
        decision=result.decision.value,
        amount_at_risk=result.amount_at_risk,
        risk_pct=result.risk_pct,
        violations=[
            {**v.__dict__, "unblocks_at": v.unblocks_at.isoformat() if v.unblocks_at else None}
            for v in result.violations
        ],
        acknowledged_warnings=ack and result.decision is Decision.WARN,
        created_at=now,
    )
    session.add(entry)
    return entry


def _same(asked: Any, stored: Any) -> bool:
    """La meme valeur, a l'arrondi de la base pres pour un montant."""
    return same_amount(asked, stored) if isinstance(asked, float) else bool(asked == stored)


def _already_opened(
    session: Session, user_id: int, client_order_id: UUID, request: PositionRequest
) -> Position | None:
    """La position deja ouverte par cette demande : double clic, ou navigateur qui la renvoie
    apres une coupure reseau. Le journal garde la demande d'origine, meme si le stop de la
    position a change depuis."""
    position = portfolio.find_by_client_order(session, user_id, client_order_id)
    if position is None:
        return None
    query = select(RiskCheck).where(
        RiskCheck.user_id == user_id, RiskCheck.position_id == position.id
    )
    first = session.exec(query.order_by(col(RiskCheck.id))).first()
    if first is None or not all(_same(v, getattr(first, k)) for k, v in request.__dict__.items()):
        # Rendre la position ferait croire au trader qu'il a ouvert ce qu'il vient de saisir.
        raise invalid_field("client_order_id", "Deja utilise pour une autre position")
    return position


def open_position(
    session: Session,
    user_id: int,
    request: PositionRequest,
    acknowledged: bool,
    price_reader: PriceReader,
    now: datetime,
    client_order_id: UUID | None = None,
) -> Position:
    """Refait le controle au prix du moment, le note au journal, puis ouvre ou refuse.

    Un blocage n'a pas de « passer outre » ; un avertissement demande la confirmation
    du trader. Une demande deja servie (meme `client_order_id`) rend sa position."""
    portfolio.lock_user(session, user_id)
    if client_order_id is not None:
        opened = _already_opened(session, user_id, client_order_id, request)
        if opened is not None:
            return opened
    verdict = check_request(session, user_id, request, price_reader, now)
    entry = _journal(session, user_id, request, verdict, acknowledged, now)
    decision = verdict.result.decision
    if decision is Decision.BLOCK or (decision is Decision.WARN and not acknowledged):
        if verdict.must_record_loss_block:
            loss_block.record_blocks(session, user_id, price_reader, now, verdict.prices)
        session.commit()  # le refus reste au journal
        raise refusal(verdict.as_json(), REFUSAL_MESSAGES)
    position = Position(
        user_id=user_id,
        **request.__dict__,
        entry_price=verdict.price.price,
        opened_at=now,
        client_order_id=client_order_id,
    )
    session.add(position)
    session.flush()
    entry.position_id = position.id
    session.commit()
    session.refresh(position)
    return position


def close_position(
    session: Session, user_id: int, position_id: int, price_reader: PriceReader, now: datetime
) -> Position:
    """Ferme au prix du moment, ou au dernier prix connu si l'actif n'est plus suivi.
    Aucun controle du gilet : une sortie n'est jamais bloquee."""
    portfolio.lock_user(session, user_id)
    position = portfolio.get_open_position(session, user_id, position_id)
    found = require_current_prices(session, price_reader, [position.symbol], now)
    record_close(session, position, found[position.symbol].price, "manual", price_reader, now)
    session.refresh(position)
    return position


def record_close(
    session: Session,
    position: Position,
    price: float,
    reason: str,
    price_reader: PriceReader,
    now: datetime,
) -> None:
    """Ecrit la fermeture et valide la transaction. L'appelant tient le verrou du trader et
    a verifie que la position est ouverte."""
    position.status, position.exit_price = "closed", price
    position.closed_at, position.close_reason = now, reason
    session.add(position)
    # La perte qu'on vient de realiser peut toucher une limite, et un gain realise juste
    # apres l'effacerait.
    loss_block.record_blocks(session, position.user_id, price_reader, now)
    session.commit()
