"""Prix en direct par WebSocket : /ws/prices (#177).

Le front ouvre la connexion (le cookie de session part avec la poignee de
main), s'abonne a des symboles et recoit leurs prix, au plus un par seconde et
par symbole. Les prix viennent du service feed, via Redis (app/feed/bus.py).

Messages du client :
    {"type": "subscribe", "symbols": ["BTCUSDC", "ETHUSDC"]}
    {"type": "unsubscribe", "symbols": ["BTCUSDC"]}
Messages du serveur :
    {"type": "status", "feed": "live" | "unavailable"}
        a l'ouverture, a chaque changement, et repete toutes les STATUS_REPEAT s : sans
        aucun message depuis 45 s, la connexion est morte, meme si le navigateur la croit
        ouverte. "unavailable" : le fournisseur ou le service feed ne repond plus, les prix
        affiches vieillissent ;
    {"type": "subscriptions", "symbols": ["BTCUSDC"]}
        apres chaque subscribe ou unsubscribe, et quand un actif est retire du suivi ou
        remis : les symboles suivis. Un symbole absent n'a plus de prix en direct ;
    {"type": "price", "symbol": "BTCUSDC", "price": 91234.5,
     "ts": "2026-12-03T18:00:00Z", "source": "binance", "open_24h": 90100.0}
        a l'abonnement (dernier prix connu, s'il existe), puis a chaque
        changement. Garder le prix au `ts` le plus recent : le dernier prix
        connu peut arriver juste apres un prix plus frais ;
    {"type": "error", "code": "invalid_message" | "unknown_symbol"
     | "too_many_symbols", "message": "..."}
Fermetures : 4401 sans session valide, ou quand la session se termine en cours
de route (deconnexion, mot de passe change ou reinitialise, compte desactive).
Apres un changement de mot de passe, le navigateur qui l'a fait a deja un
nouveau cookie : un flux rouvert avec lui est accepte. Le front verifie donc la
session (GET /users/me) : valide, il rouvre le flux ; terminee, il renvoie vers
la connexion. Une origine etrangere est refusee des la poignee de
main (HTTP 403) : un autre site ne peut pas ouvrir ce flux avec le cookie du
trader (detournement de WebSocket entre sites).
"""

from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Annotated, Any, Literal

import anyio
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field, ValidationError
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketState

from app.api.deps import SESSION_COOKIE, SessionDep
from app.core.config import get_settings
from app.core.logging import log
from app.core.origin import origin_allowed
from app.feed import bus
from app.services.accounts import resolve_session
from app.services.market import Symbol, active_symbols

router = APIRouter(tags=["live"])

CLOSE_UNAUTHORIZED = 4401  # code applicatif, comme le 401 du HTTP
MAX_SYMBOLS = 50  # par connexion
STATUS_EVERY = 5.0  # secondes entre deux lectures de l'etat du flux
STATUS_REPEAT = 20.0  # secondes entre deux envois d'un etat inchange
SESSION_EVERY = 60.0  # secondes entre deux controles de la session
HINT = 'Attendu : {"type": "subscribe" | "unsubscribe", "symbols": ["BTCUSDC", ...]}'


class ClientMessage(BaseModel):
    type: Literal["subscribe", "unsubscribe"]
    symbols: list[Symbol] = Field(min_length=1)  # MAX_SYMBOLS : verifie par subscribe


class SessionEndedError(Exception):
    """La session a expire ou a ete fermee pendant que le flux etait ouvert."""


async def get_redis() -> AsyncIterator[Redis]:
    """Client Redis de la connexion, ferme avec elle."""
    redis = Redis.from_url(get_settings().redis_url)
    try:
        yield redis
    finally:
        await redis.aclose()


RedisDep = Annotated[Redis, Depends(get_redis)]


def allowed_symbols(session: Session, token: str | None) -> set[str] | None:
    """Symboles a prix en direct si la session est valide, sinon None.

    Rend aussitot la connexion a la base : un WebSocket reste ouvert des heures
    et ne doit pas garder une connexion du pool."""
    try:
        user = resolve_session(session, token) if token else None
        if user is None:
            return None
        return set(active_symbols(session, get_settings().FEED_PROVIDER))
    finally:
        session.close()


class Connection:
    """Un navigateur connecte : ses abonnements, et ses envois un par un."""

    def __init__(self, websocket: WebSocket, redis: Redis, allowed: set[str]) -> None:
        self.websocket = websocket
        self.redis = redis
        self.allowed = allowed  # symboles que le feed diffuse
        # Symboles demandes par le client. Un actif retire du suivi y reste : remis, ses prix
        # reprennent sans nouvelle demande.
        self.symbols: set[str] = set()
        self.feed: str | None = None  # dernier etat du flux envoye
        self._lock = anyio.Lock()

    @property
    def followed(self) -> set[str]:
        """Les symboles dont le client recoit les prix."""
        return self.symbols & self.allowed

    async def send(self, message: dict[str, Any]) -> None:
        async with self._lock:
            await self.websocket.send_json(message)

    async def send_price(self, price: bus.Price) -> None:
        await self.send({"type": "price", **price.model_dump(mode="json")})

    async def send_subscriptions(self) -> None:
        await self.send({"type": "subscriptions", "symbols": sorted(self.followed)})

    async def error(self, code: str, message: str) -> None:
        await self.send({"type": "error", "code": code, "message": message})

    async def close(self, code: int, reason: str) -> None:
        ws = self.websocket
        if WebSocketState.CONNECTED == ws.client_state == ws.application_state:
            with suppress(RuntimeError):  # le client est parti entre-temps
                await ws.close(code, reason)

    async def receive(self) -> None:
        """Messages du client : abonnements et desabonnements."""
        while True:
            message = await self.websocket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code", 1000))
            try:
                request = ClientMessage.model_validate_json(message.get("text") or "")
            except ValidationError:
                await self.error("invalid_message", HINT)
                continue
            if request.type == "subscribe":
                await self.subscribe(set(request.symbols))
            else:
                self.symbols -= set(request.symbols)
                await self.send_subscriptions()

    async def subscribe(self, symbols: set[str]) -> None:
        unknown = symbols - self.allowed
        if unknown:
            await self.error(
                "unknown_symbol", f"Pas de prix en direct pour : {', '.join(sorted(unknown))}"
            )
        new = (symbols & self.allowed) - self.symbols
        if len(self.symbols) + len(new) > MAX_SYMBOLS:
            await self.error("too_many_symbols", f"{MAX_SYMBOLS} symboles au plus par connexion")
            new = set()
        # Suivi d'abord, dernier prix ensuite : aucun prix publie entre les deux
        # n'est perdu (le client garde le plus recent, voir le docstring).
        self.symbols |= new
        await self.send_subscriptions()
        for price in await bus.last_prices(self.redis, sorted(new)):
            await self.send_price(price)

    async def forward(self, pubsub: PubSub) -> None:
        """Prix publies par le feed -> client, pour les seuls symboles suivis."""
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            try:
                prices = bus.decode(message["data"])
            except ValidationError:
                log.warning("live.bad_message")
                continue
            for price in prices:
                if price.symbol in self.followed:
                    await self.send_price(price)

    async def watch(self, session: Session, token: str) -> None:
        """Etat du flux lu toutes les STATUS_EVERY s, envoye s'il change ou toutes les
        STATUS_REPEAT s ; session et actifs suivis toutes les SESSION_EVERY s."""
        since_check = since_status = 0.0
        while True:
            feed = "live" if await bus.feed_live(self.redis) else "unavailable"
            if feed != self.feed or since_status >= STATUS_REPEAT:
                self.feed = feed
                since_status = 0.0
                await self.send({"type": "status", "feed": feed})
            await anyio.sleep(STATUS_EVERY)
            since_status += STATUS_EVERY
            since_check += STATUS_EVERY
            if since_check < SESSION_EVERY:
                continue
            since_check = 0.0
            allowed = await run_in_threadpool(allowed_symbols, session, token)
            if allowed is None:
                raise SessionEndedError
            before = self.followed
            self.allowed = allowed
            if self.followed != before:  # actif retire du suivi, ou remis
                await self.send_subscriptions()


@router.websocket("/ws/prices")
async def live_prices(websocket: WebSocket, session: SessionDep, redis: RedisDep) -> None:
    if not origin_allowed(websocket.headers.get("origin")):
        # Refus avant accept : le serveur repond 403 a la poignee de main.
        await websocket.close(status.WS_1008_POLICY_VIOLATION)
        return
    token = websocket.cookies.get(SESSION_COOKIE)
    allowed = await run_in_threadpool(allowed_symbols, session, token)
    await websocket.accept()
    if token is None or allowed is None:
        await websocket.close(CLOSE_UNAUTHORIZED, "Authentification requise")
        return
    connection = Connection(websocket, redis, allowed)
    try:
        async with redis.pubsub() as pubsub:
            # Abonne avant d'ecouter : sans abonnement, listen() s'arrete aussitot.
            await pubsub.subscribe(bus.PRICES_CHANNEL)
            # Groupe de taches anyio (celui de Starlette) : il garde l'annulation
            # intacte meme si une tache echoue au meme moment, ce que
            # asyncio.TaskGroup ne fait pas en Python 3.11.
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(connection.receive)
                tasks.start_soon(connection.forward, pubsub)
                tasks.start_soon(connection.watch, session, token)
    except* WebSocketDisconnect:
        pass  # le client est parti
    except* SessionEndedError:
        await connection.close(CLOSE_UNAUTHORIZED, "Session terminee")
    except* Exception as errors:  # noqa: BLE001 - toute panne ferme proprement le flux
        log.warning("live.failed", errors=[type(e).__name__ for e in errors.exceptions])
        await connection.close(status.WS_1011_INTERNAL_ERROR, "Erreur interne")
