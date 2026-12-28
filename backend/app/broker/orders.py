"""Envoyer un ordre au courtier (docs/PONT-MT5.md, partie 5 ; docs/API.md, 8.6).

Un clic vaut un ordre au plus. Sentinel ne renvoie jamais un ordre : s'il ne sait pas ce qu'il
est devenu, il le dit, et c'est au trader de regarder dans MetaTrader."""

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

from fastapi import status
from pydantic_core import to_jsonable_python
from redis import Redis
from sqlmodel import Session, col, select

from app.broker import pairing
from app.broker.accounts import account_id_of
from app.broker.check import Mt5Request, Mt5Verdict, check_request, mt5_disconnected
from app.broker.live import LiveState
from app.core.config import get_settings
from app.core.errors import ApiError, invalid_field
from app.models import Mt5Order, Mt5Position
from app.models.base import as_utc
from app.risk.check import Decision, StopIssue, loss_per_unit
from app.services import audit
from app.services.amounts import same_amount
from app.services.gilet import check_json, refusal
from app.services.portfolio import lock_user

# Passe ce delai, l'ordre ne part plus : le prix que le trader a vu est trop vieux.
ORDER_LIFETIME = timedelta(seconds=30)
# Un ordre remis a la derniere seconde a encore ce temps pour repondre.
ANSWER_GRACE = timedelta(seconds=10)
# La position d'un ordre execute arrive avec son resultat ; au-dela, on ne l'attend plus.
POSITION_GRACE = timedelta(seconds=60)

REFUSAL_MESSAGES = {
    Decision.BLOCK: "Ordre bloque par vos limites",
    Decision.WARN: "Ordre au-dela de vos limites",
}


class OrderStatus(StrEnum):
    WAITING = "waiting"  # pas encore remis a MetaTrader
    SENT = "sent"  # remis, resultat attendu
    FILLED = "filled"
    REJECTED = "rejected"
    EXPIRED = "expired"  # jamais remis : rien n'est parti
    UNKNOWN = "unknown"  # remis, sans reponse : verifier dans MetaTrader


def status_at(order: Mt5Order, now: datetime) -> OrderStatus:
    expires_at = as_utc(order.expires_at)
    if order.status == "waiting" and now >= expires_at:
        return OrderStatus.EXPIRED
    if order.status == "sent" and now >= expires_at + ANSWER_GRACE:
        return OrderStatus.UNKNOWN
    return OrderStatus(order.status)


def orders_refusal(state: LiveState) -> ApiError | None:
    """Pourquoi aucun ordre ne peut partir vers ce compte, ou None. Verifie au clic, et de
    nouveau au moment de remettre l'ordre."""

    def refused(code: str, message: str) -> ApiError:
        return ApiError(status.HTTP_409_CONFLICT, code, message)

    if not get_settings().MT5_ORDERS_ENABLED:
        return refused("mt5_orders_disabled", "L'envoi d'ordres est coupe sur ce serveur")
    # Volontairement sans reglage : l'argent reel attend l'avis juridique, et une PR relue.
    if state.account_type != "demo":
        return refused("mt5_not_demo", "Sentinel n'envoie d'ordres que sur un compte demo")
    if state.margin_mode != "hedging":
        return refused(
            "mt5_netting",
            "Ce compte MT5 fusionne les positions d'un meme actif : Sentinel n'y envoie rien",
        )
    if not state.trade_allowed:
        return refused(
            "mt5_trading_off", "Activez le trading algorithmique dans MetaTrader, puis reessayez"
        )
    return None


def place_order(
    session: Session,
    redis: Redis,
    user_id: int,
    request: Mt5Request,
    client_order_id: UUID,
    acknowledged: bool,
    now: datetime,
) -> Mt5Order:
    """Refait le controle au prix du courtier, puis enregistre l'ordre ou le refuse. MetaTrader
    le recoit a son prochain message. Une demande deja recue rend son ordre."""
    lock_user(session, user_id)
    placed = _already_placed(session, user_id, client_order_id, request)
    if placed is not None:
        return placed
    verdict = check_request(session, redis, user_id, request, now)
    unavailable = orders_refusal(verdict.state)
    if unavailable is not None:
        raise unavailable
    _refuse_wrong_side(request, verdict)
    if _in_progress(session, user_id, now):
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "mt5_order_pending",
            "Un ordre est deja en cours : attendez son resultat",
        )
    check = check_json(verdict.result, verdict.entry_price, verdict.price_ts)
    journal = {"request": to_jsonable_python(request), "check": to_jsonable_python(check)}
    decision = verdict.result.decision
    if decision is Decision.BLOCK or (decision is Decision.WARN and not acknowledged):
        audit.record(session, "mt5_order_refused", user_id, **journal)
        session.commit()  # le refus reste au journal
        raise refusal(check, REFUSAL_MESSAGES)
    order = _new_order(session, user_id, request, verdict, client_order_id, now)
    order.risk_check = journal["check"]
    order.acknowledged_warnings = decision is Decision.WARN
    session.add(order)
    audit.record(
        session,
        "mt5_order_confirmed",
        user_id,
        order=order.bridge_order_id,
        acknowledged_warnings=order.acknowledged_warnings,
        **journal,
    )
    session.commit()
    session.refresh(order)
    return order


def _new_order(
    session: Session,
    user_id: int,
    request: Mt5Request,
    verdict: Mt5Verdict,
    client_order_id: UUID,
    now: datetime,
) -> Mt5Order:
    bridge = pairing.active_bridge(session, user_id)
    if bridge is None or bridge.id is None:  # deconnecte depuis le controle
        raise mt5_disconnected()
    return Mt5Order(
        user_id=user_id,
        account_id=account_id_of(verdict.account),
        bridge_id=bridge.id,
        client_order_id=client_order_id,
        bridge_order_id=f"S-{pairing.random_code(12)}",
        symbol=verdict.symbol,
        entry_price=verdict.entry_price,
        created_at=now,
        expires_at=now + ORDER_LIFETIME,
        **request.__dict__,
    )


def _already_placed(
    session: Session, user_id: int, client_order_id: UUID, request: Mt5Request
) -> Mt5Order | None:
    """L'ordre deja cree par cette demande : double clic, ou navigateur qui la renvoie apres
    une coupure reseau. Meme expire ou refuse : un nouvel essai demande un nouvel identifiant."""
    order = find_order(session, user_id, client_order_id)
    if order is not None and not _same_request(order, request):
        raise invalid_field("client_order_id", "Deja utilise pour un autre ordre")
    return order


def _same_request(order: Mt5Order, request: Mt5Request) -> bool:
    def same(asked: Any, stored: Any) -> bool:
        return same_amount(asked, stored) if isinstance(asked, float) else bool(asked == stored)

    return all(same(value, getattr(order, name)) for name, value in request.__dict__.items())


def _refuse_wrong_side(request: Mt5Request, verdict: Mt5Verdict) -> None:
    """Le courtier refuserait cet ordre ; le contrat aussi (OrderRequest)."""
    entry = verdict.entry_price
    if verdict.result.stop_issue is StopIssue.WRONG_SIDE:
        raise invalid_field("stop_price", f"Le stop est du mauvais cote du prix ({entry})")
    target = request.target_price
    if target is not None and loss_per_unit(request.side, entry, target) >= 0:
        raise invalid_field("target_price", f"L'objectif est du mauvais cote du prix ({entry})")


def _in_progress(session: Session, user_id: int, now: datetime) -> bool:
    """Le dernier ordre peut encore ouvrir une position que le gilet ne voit pas : en accepter
    un autre compterait l'exposition et les trades sans lui."""
    query = select(Mt5Order).where(Mt5Order.user_id == user_id)
    last = session.exec(query.order_by(col(Mt5Order.id).desc()).limit(1)).first()
    if last is None:
        return False
    current = status_at(last, now)
    if current is OrderStatus.FILLED and last.answered_at is not None:
        position = select(Mt5Position.id).where(
            Mt5Position.account_id == last.account_id,
            Mt5Position.position_id == last.position_id,
        )
        waited = now - as_utc(last.answered_at)
        return waited < POSITION_GRACE and session.exec(position).first() is None
    return current in (OrderStatus.WAITING, OrderStatus.SENT)


def find_order(session: Session, user_id: int, client_order_id: UUID) -> Mt5Order | None:
    query = select(Mt5Order).where(
        Mt5Order.user_id == user_id, Mt5Order.client_order_id == client_order_id
    )
    return session.exec(query).first()
