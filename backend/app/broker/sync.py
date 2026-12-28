"""Un cycle du pont : l'EA envoie l'etat du compte, chaque seconde (docs/PONT-MT5.md, 4)."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from redis import Redis
from sqlmodel import Session

from app.broker import accounts, delivery, gilet, live, positions
from app.broker.messages import MAX_CLOSURES, SyncIn, SyncOut
from app.core.errors import ApiError, invalid_field
from app.core.logging import log
from app.models import Mt5Bridge
from app.services.portfolio import lock_user

# MT5 donne l'heure du courtier, souvent en avance de deux ou trois heures sur UTC. Un EA qui
# oublie de la convertir rangerait les pertes du soir dans la journee du lendemain.
CLOCK_TOLERANCE = timedelta(minutes=5)


def sync(session: Session, redis: Redis, bridge: Mt5Bridge, body: SyncIn) -> SyncOut:
    """Enregistre l'etat du compte et rend ce que l'EA doit savoir."""
    user_id = bridge.user_id
    lock_user(session, user_id)
    now = datetime.now(UTC)  # apres l'attente du verrou
    session.refresh(bridge)
    if bridge.revoked_at is not None:  # revoque pendant l'attente du verrou
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Pont inconnu ou revoque")
    _refuse_wrong_clock(body, now)
    previous = live.read_state(redis, user_id)
    if previous and previous.connected(now):
        _refuse_second_terminal(previous, body)
        _refuse_overtaken(previous, body)
    account = accounts.account_of_bridge(session, bridge, body.account, now)
    since = positions.wanted_since(session, account)
    account_id = accounts.account_id_of(account)
    acked = delivery.record_results(session, account_id, body.results, now)
    reading = positions.record(session, account_id, body, now)
    quotes = {q.broker_symbol: q for q in body.quotes}
    complete = reading.settled and _history_complete(body, since)
    if gilet.watch(session, account, body.account.balance, quotes, reading, complete, now):
        log.info("mt5.loss_blocked", user_id=user_id)
    state = live.LiveState(
        received_at=now,
        sent_at=body.account.ts,
        instance_id=body.instance_id,
        account_type=body.account.account_type,
        margin_mode=body.account.margin_mode,
        trade_allowed=body.account.trade_allowed,
        currency=body.account.currency,
        balance=body.account.balance,
        equity=body.account.equity,
        history_complete=complete,
        quotes=quotes,
    )
    if body.symbols is not None:
        live.save_symbols(redis, user_id, body.symbols)
    answer = SyncOut(
        server_time=now,
        closed_since=positions.wanted_since(session, account, reading.missing),
        send_symbols=not live.symbols_known(redis, user_id),
        acked_results=acked,
        orders=delivery.deliver(session, bridge, state, now),
    )
    # Avant de rendre le verrou : l'etat d'un pont qu'on revoque ne doit pas reapparaitre.
    live.save_state(redis, user_id, state)
    try:
        session.commit()
    except Exception:
        live.forget(redis, user_id)  # la base n'a rien garde : cet etat mentirait
        raise
    return answer


def _history_complete(body: SyncIn, since: datetime) -> bool:
    """L'EA a bien cherche les fermetures depuis `since`, et les a toutes envoyees."""
    asked = body.closed_since is not None and body.closed_since <= since
    return asked and len(body.closed_positions) < MAX_CLOSURES


def _dates(body: SyncIn) -> Iterator[tuple[str, datetime]]:
    yield "account", body.account.ts
    yield from (("positions", p.opened_at) for p in body.positions)
    yield from (("closed_positions", c.closed_at) for c in body.closed_positions)
    yield from (("quotes", q.ts) for q in body.quotes)
    yield from (("results", r.ts) for r in body.results)


def _refuse_wrong_clock(body: SyncIn, now: datetime) -> None:
    """L'EA date tout avec l'horloge du PC : si elle est fausse, une perte de ce matin serait
    rangee dans la journee d'hier."""
    if body.account.ts < now - CLOCK_TOLERANCE:
        raise invalid_field("account", "L'horloge de l'ordinateur retarde : la remettre a l'heure")
    for field, date in _dates(body):
        if date > now + CLOCK_TOLERANCE:
            raise invalid_field(
                field, "Date dans le futur : convertir l'heure du courtier en UTC avant l'envoi"
            )


def _refuse_overtaken(previous: live.LiveState, body: SyncIn) -> None:
    """L'EA n'a pas attendu la reponse et a deja envoye un message plus recent : celui-ci
    montrerait comme ouverte une position fermee depuis."""
    if body.account.ts < previous.sent_at:
        raise ApiError(
            status.HTTP_409_CONFLICT, "stale_message", "Un message plus recent est deja arrive"
        )


def _refuse_second_terminal(previous: live.LiveState, body: SyncIn) -> None:
    """Deux EA avec le meme jeton : le premier garde la place tant qu'il parle."""
    if previous.instance_id != body.instance_id:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "bridge_in_use",
            "Sentinel Bridge tourne deja dans une autre fenetre de MetaTrader",
        )
