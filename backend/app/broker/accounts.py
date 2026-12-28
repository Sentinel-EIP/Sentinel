"""Le compte MT5 du trader : celui que son pont montre."""

from datetime import datetime

from fastapi import status
from sqlmodel import Session, col, select

from app.broker.messages import AccountIn
from app.core.errors import ApiError
from app.core.security import token_hash
from app.models import Mt5Account, Mt5Bridge
from app.risk.limits import week_start


def account_of_bridge(
    session: Session, bridge: Mt5Bridge, sent: AccountIn, now: datetime
) -> Mt5Account:
    """Le compte de ce pont, lie au premier message. Un autre compte ensuite : 409, car ses
    pertes et ses positions se melangeraient a celles du premier."""
    ref = token_hash(sent.account_ref)
    if bridge.account_id is not None:
        account = session.get_one(Mt5Account, bridge.account_id)
        if account.account_ref != ref:
            raise ApiError(
                status.HTTP_409_CONFLICT,
                "account_changed",
                "Le compte MetaTrader a change : refaites l'appairage depuis Sentinel",
            )
        return account
    query = select(Mt5Account).where(
        Mt5Account.user_id == bridge.user_id, Mt5Account.account_ref == ref
    )
    account = session.exec(query).one_or_none() or Mt5Account(
        user_id=bridge.user_id,
        account_ref=ref,
        currency=sent.currency,
        history_since=week_start(now),
    )
    session.add(account)
    session.flush()
    bridge.account_id = account.id
    session.add(bridge)
    return account


def account_id_of(account: Mt5Account) -> int:
    """L'identifiant d'un compte lu en base : jamais absent."""
    assert account.id is not None  # noqa: S101 - affine le type pour mypy, jamais faux
    return account.id


def current_account(session: Session, user_id: int) -> Mt5Account | None:
    """Le dernier compte montre par un pont, relie ou non en ce moment."""
    query = (
        select(Mt5Account)
        .join(Mt5Bridge, col(Mt5Bridge.account_id) == col(Mt5Account.id))
        .where(Mt5Bridge.user_id == user_id)
        .order_by(col(Mt5Bridge.id).desc())
    )
    return session.exec(query.limit(1)).first()
