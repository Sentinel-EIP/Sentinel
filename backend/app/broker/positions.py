"""Enregistrer les positions et les fermetures envoyees par le courtier (docs/PONT-MT5.md,
partie 4). PostgreSQL ne recoit que ce qui change. L'appelant valide la transaction."""

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlmodel import Session, col, func, or_, select

from app.broker.messages import ClosedPositionIn, OpenPositionIn, SyncIn
from app.models import Mt5Account, Mt5Closure, Mt5Position, Mt5PositionChange
from app.models.base import as_utc
from app.services.amounts import same_amount

# Une fermeture peut apparaitre dans l'historique de MT5 un peu apres une plus recente : on
# redemande les dernieres minutes. Une fermeture deja connue n'est pas comptee deux fois.
OVERLAP = timedelta(minutes=5)
# Arrondis cumules des fermetures partielles, bien sous le plus petit pas d'un courtier.
QUANTITY_MARGIN = 1e-7


def wanted_since(
    session: Session, account: Mt5Account, missing: Sequence[Mt5Position] = ()
) -> datetime:
    """Depuis quand l'EA doit renvoyer les fermetures. A la seconde, comme les dates de MT5.
    `missing` : les positions dont une fermeture n'est pas arrivee. On remonte alors a
    l'ouverture de la plus ancienne : sinon, une fermeture plus recente la ferait oublier."""
    since = as_utc(account.history_since)
    query = select(func.max(Mt5Closure.closed_at)).where(Mt5Closure.account_id == account.id)
    last = session.exec(query).one()
    if last is None:
        return since
    oldest = min([as_utc(last) - OVERLAP, *(as_utc(p.opened_at) for p in missing)])
    return max(since, oldest.replace(microsecond=0))


@dataclass(frozen=True)
class Reading:
    """Ce qu'un message laisse dans le doute."""

    # Il reste moins que « ouvert - ferme » : une fermeture, meme partielle, n'est pas arrivee.
    missing: Sequence[Mt5Position]
    # Il reste plus : la position a ete lue juste avant sa fermeture. Le message suivant tranche.
    unsure: Collection[Mt5Position]

    @property
    def settled(self) -> bool:
        return not self.missing and not self.unsure


def record(session: Session, account_id: int, body: SyncIn, now: datetime) -> Reading:
    """Met la base a l'image du compte. Une position n'est fermee, et son resultat connu, que
    si ses fermetures couvrent tout ce qui a ete ouvert."""
    newly_closed = _record_closures(session, account_id, body.closed_positions)
    sent = {p.position_id: p for p in body.positions}
    closed = {c.position_id: c for c in body.closed_positions}
    rows = _known_positions(session, account_id, sent.keys() | closed.keys())
    for position_id, first_seen in (closed | sent).items():
        # Ouverte et fermee entre deux messages, ou avant le premier : jamais vue ouverte.
        if position_id not in rows:
            rows[position_id] = _new_row(account_id, first_seen)
            session.add(rows[position_id])
    session.flush()
    for position_id, quantity in newly_closed.items():
        rows[position_id].closed_quantity += quantity
    missing: list[Mt5Position] = []
    unsure: list[Mt5Position] = []
    finished: list[Mt5Position] = []
    for position_id, row in rows.items():
        position, has_news = sent.get(position_id), position_id in newly_closed
        gap = (position.quantity if position else 0) + row.closed_quantity - row.total_quantity
        margin = QUANTITY_MARGIN * max(1.0, row.total_quantity)
        if gap > margin and position and has_news:
            unsure.append(row)
            continue
        if gap > margin:  # premiere lecture, ou renfort sur un compte netting
            row.total_quantity += gap
        if position:
            _update(session, row, position, now)
        if gap < -margin:
            missing.append(row)
        elif position is None and (row.status == "open" or has_news):
            finished.append(row)
    session.flush()
    _close(session, account_id, finished)
    session.flush()
    return Reading(missing, unsure)


def _record_closures(
    session: Session, account_id: int, closed: Sequence[ClosedPositionIn]
) -> dict[int, float]:
    """Ajoute les fermetures pas encore connues. Rend, par position, la quantite fermee."""
    query = select(Mt5Closure.close_id).where(
        Mt5Closure.account_id == account_id,
        col(Mt5Closure.close_id).in_([c.close_id for c in closed]),
    )
    known = set(session.exec(query)) if closed else set()
    new = {c.close_id: c for c in closed if c.close_id not in known}
    quantities: defaultdict[int, float] = defaultdict(float)
    for c in new.values():
        quantities[c.position_id] += c.quantity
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
    return quantities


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
        total_quantity=position.quantity,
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
    """Ferme ces positions, avec le resultat de toutes leurs fermetures."""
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
