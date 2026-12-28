"""Remettre un ordre a l'Expert Advisor, et recevoir son resultat (docs/PONT-MT5.md, partie 5).
L'appelant tient le verrou du trader et valide la transaction avant de repondre."""

from collections.abc import Sequence
from datetime import datetime

from sqlmodel import Session, col, select

from app.broker.gilet import loss_blocked
from app.broker.live import LiveState
from app.broker.messages import OrderOut, OrderResultIn
from app.broker.orders import orders_refusal
from app.core.logging import log
from app.models import Mt5Bridge, Mt5Order
from app.models.base import as_utc
from app.risk.check import Side
from app.services import audit


def deliver(session: Session, bridge: Mt5Bridge, state: LiveState, now: datetime) -> list[OrderOut]:
    """Les ordres a executer maintenant, notes « remis » : ils ne le seront plus jamais, meme si
    cette reponse se perd en route."""
    if not state.history_complete or orders_refusal(state) is not None:
        return []
    query = select(Mt5Order).where(
        Mt5Order.bridge_id == bridge.id,
        Mt5Order.status == "waiting",
        col(Mt5Order.expires_at) > now,
    )
    waiting = session.exec(query.order_by(col(Mt5Order.id))).all()
    if waiting and any(loss_blocked(session, bridge.user_id, now)):
        for order in waiting:
            _refuse_after_loss(session, order, now)
        return []
    for order in waiting:
        order.status, order.sent_at = "sent", now
        session.add(order)
        audit.record(session, "mt5_order_sent", order.user_id, order=order.bridge_order_id)
    return [_order_out(order) for order in waiting]


def _refuse_after_loss(session: Session, order: Mt5Order, now: datetime) -> None:
    """La limite de perte a ete touchee entre le clic et l'envoi : rien ne part."""
    order.status, order.answered_at = "rejected", now
    order.rejected_by, order.reason = "sentinel", "risk_limit"
    order.message = "Limite de perte atteinte avant l'envoi"
    session.add(order)
    _audit_result(session, order)


def _order_out(order: Mt5Order) -> OrderOut:
    return OrderOut(
        client_order_id=order.bridge_order_id,
        symbol=order.symbol,
        broker_symbol=order.broker_symbol,
        side=Side(order.side),
        quantity=order.quantity,
        stop_price=order.stop_price,
        target_price=order.target_price,
        created_at=as_utc(order.created_at),
        expires_at=as_utc(order.expires_at),
    )


def record_results(
    session: Session, account_id: int, results: Sequence[OrderResultIn], now: datetime
) -> list[str]:
    """Enregistre les resultats et rend ceux que l'EA n'a plus a renvoyer : tous. Un resultat
    tardif corrige un « etat inconnu » ; un resultat deja recu ne change rien."""
    for result in results:
        query = select(Mt5Order).where(
            Mt5Order.account_id == account_id, Mt5Order.bridge_order_id == result.client_order_id
        )
        order = session.exec(query).first()
        if order is None:  # base remise a zero : l'EA le renverrait sans fin
            log.warning("mt5.unknown_order_result", account_id=account_id, status=result.status)
        elif order.answered_at is None:
            _record(session, order, result, now)
    return [result.client_order_id for result in results]


def _record(session: Session, order: Mt5Order, result: OrderResultIn, now: datetime) -> None:
    order.status, order.answered_at = result.status, now
    order.broker_order_id, order.position_id = result.order_id, result.position_id
    order.filled_price, order.filled_quantity = result.price, result.quantity
    order.filled_at = result.ts if result.status == "filled" else None
    order.rejected_by, order.reason = result.rejected_by, result.reason
    order.message, order.retcode = result.message, result.retcode
    session.add(order)
    session.flush()
    _audit_result(session, order)


def _audit_result(session: Session, order: Mt5Order) -> None:
    audit.record(
        session,
        "mt5_order_answered",
        order.user_id,
        order=order.bridge_order_id,
        status=order.status,
        reason=order.reason,
        retcode=order.retcode,
    )
