"""Enregistrer les positions et les fermetures envoyees par le courtier (docs/PONT-MT5.md,
partie 4). PostgreSQL ne recoit que ce qui change. L'appelant valide la transaction."""

from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta

from sqlmodel import Session, col, func, or_, select

from app.broker.messages import ClosedPositionIn, OpenPositionIn, SyncIn
from app.models import Mt5Account, Mt5Closure, Mt5Position, Mt5PositionChange
from app.models.base import as_utc
from app.services.amounts import same_amount

# Une fermeture peut apparaitre dans l'historique de MT5 un peu apres une plus recente : on
# redemande les dernieres minutes. Une fermeture deja connue n'est pas comptee deux fois.
OVERLAP = timedelta(minutes=5)


def wanted_since(
    session: Session, account: Mt5Account, missing: Sequence[Mt5Position] = ()
) -> datetime:
    """Depuis quand l'EA doit renvoyer les fermetures. A la seconde, comme les dates de MT5.
    `missing` : les positions disparues sans leur fermeture. On remonte alors a l'ouverture de
    la plus ancienne : sinon, une fermeture plus recente la ferait oublier pour toujours."""
    since = as_utc(account.history_since)
    query = select(func.max(Mt5Closure.closed_at)).where(Mt5Closure.account_id == account.id)
    last = session.exec(query).one()
    if last is None:
        return since
    oldest = min([as_utc(last) - OVERLAP, *(as_utc(p.opened_at) for p in missing)])
    return max(since, oldest.replace(microsecond=0))


def record(session: Session, account_id: int, body: SyncIn, now: datetime) -> Sequence[Mt5Position]:
    """Met la base a l'image du compte. Rend les positions disparues sans leur fermeture : le
    solde a deja bouge, mais Sentinel ne sait pas encore de combien."""
    newly_closed = _record_closures(session, account_id, body.closed_positions)
    sent = {p.position_id: p for p in body.positions}
    mentioned = sent.keys() | {c.position_id for c in body.closed_positions}
    rows = _known_positions(session, account_id, mentioned)
    for position_id, position in sent.items():
        if position_id in rows:
            _update(session, rows[position_id], position, now)
        else:
            session.add(_new_row(account_id, position))
    for closed in body.closed_positions:
        # Ouverte et fermee entre deux messages, ou avant le premier : jamais vue ouverte.
        if closed.position_id not in rows and closed.position_id not in sent:
            rows[closed.position_id] = _new_row(account_id, closed)
    gone = [
        row
        for position_id, row in rows.items()
        if position_id not in sent and (row.status == "open" or position_id in newly_closed)
    ]
    _close(session, account_id, gone)
    session.flush()
    return [row for row in gone if row.status == "open"]


def _record_closures(
    session: Session, account_id: int, closed: Sequence[ClosedPositionIn]
) -> set[int]:
    """Ajoute les fermetures pas encore connues, et rend les positions concernees."""
    query = select(Mt5Closure.close_id).where(
        Mt5Closure.account_id == account_id,
        col(Mt5Closure.close_id).in_([c.close_id for c in closed]),
    )
    known = set(session.exec(query)) if closed else set()
    new = {c.close_id: c for c in closed if c.close_id not in known}
    for c in new.values():
        session.add(
            Mt5Closure(
                account_id=account_id,
                close_id=c.close_id,
                position_id=c.position_id,
                quantity=c.quantity,
                exit_price=c.exit_price,
                pnl=c.pnl,
                close_reason=c.close_reason,
                closed_at=c.closed_at,
            )
        )
    session.flush()
    return {c.position_id for c in new.values()}


def _known_positions(
    session: Session, account_id: int, position_ids: Collection[int]
) -> dict[int, Mt5Position]:
    """Les positions encore ouvertes pour Sentinel, et celles dont parle le message."""
    query = select(Mt5Position).where(
        Mt5Position.account_id == account_id,
        or_(Mt5Position.status == "open", col(Mt5Position.position_id).in_(position_ids)),
    )
    return {row.position_id: row for row in session.exec(query)}


def _new_row(account_id: int, position: OpenPositionIn | ClosedPositionIn) -> Mt5Position:
    return Mt5Position(
        account_id=account_id,
        position_id=position.position_id,
        broker_symbol=position.broker_symbol,
        side=position.side.value,
        quantity=position.quantity,
        entry_price=position.entry_price,
        stop_price=position.stop_price,
        target_price=position.target_price,
        from_sentinel=position.from_sentinel,
        opened_at=position.opened_at,
    )


def _update(session: Session, row: Mt5Position, sent: OpenPositionIn, now: datetime) -> None:
    assert row.id is not None  # noqa: S101 - lue en base, affine le type pour mypy
    old = (row.stop_price, row.target_price)
    if not (same_amount(old[0], sent.stop_price) and same_amount(old[1], sent.target_price)):
        # Eloigner son stop pour ne pas etre sorti est un comportement a risque : l'ancienne
        # valeur reste lisible, comme en simulation (#197).
        session.add(
            Mt5PositionChange(
                mt5_position_id=row.id,
                old_stop_price=old[0],
                new_stop_price=sent.stop_price,
                old_target_price=old[1],
                new_target_price=sent.target_price,
                modified_at=now,
            )
        )
        row.stop_price, row.target_price = sent.stop_price, sent.target_price
    # Fermeture partielle ; et sur un compte netting, renfort ou retournement.
    if not same_amount(row.quantity, sent.quantity):
        row.quantity = sent.quantity
    if not same_amount(row.entry_price, sent.entry_price):
        row.entry_price = sent.entry_price
    row.side = sent.side.value
    if row.status == "closed":  # le courtier la dit ouverte : c'est lui qui a raison
        row.status = "open"
        row.closed_at = row.exit_price = row.close_reason = row.pnl = None
    session.add(row)


def _close(session: Session, account_id: int, rows: Sequence[Mt5Position]) -> None:
    """Ferme ces positions avec leurs fermetures. Une position absente du message sans
    fermeture connue reste ouverte : sa perte sortirait sinon du calcul, sans etre realisee."""
    if not rows:
        return
    closures: defaultdict[int, list[Mt5Closure]] = defaultdict(list)
    query = select(Mt5Closure).where(
        Mt5Closure.account_id == account_id,
        col(Mt5Closure.position_id).in_([row.position_id for row in rows]),
    )
    for closure in session.exec(query.order_by(col(Mt5Closure.closed_at))):
        closures[closure.position_id].append(closure)
    for row in rows:
        parts = closures[row.position_id]
        if not parts:
            continue
        row.status, row.closed_at = "closed", parts[-1].closed_at
        row.close_reason = parts[-1].close_reason
        row.quantity = sum(p.quantity for p in parts)
        row.exit_price = sum(p.quantity * p.exit_price for p in parts) / row.quantity
        row.pnl = sum(p.pnl for p in parts)
        session.add(row)


def list_open(session: Session, account_id: int) -> Sequence[Mt5Position]:
    query = select(Mt5Position).where(
        Mt5Position.account_id == account_id, Mt5Position.status == "open"
    )
    return session.exec(query).all()


def list_positions(
    session: Session, account_id: int, status: str | None, limit: int
) -> Sequence[Mt5Position]:
    query = select(Mt5Position).where(Mt5Position.account_id == account_id)
    if status is not None:
        query = query.where(Mt5Position.status == status)
    query = query.order_by(col(Mt5Position.opened_at).desc(), col(Mt5Position.position_id).desc())
    return session.exec(query.limit(limit)).all()
