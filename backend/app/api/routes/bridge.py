"""Routes appelees par l'Expert Advisor « Sentinel Bridge » (docs/PONT-MT5.md). Ni cookie ni
session : un code d'appairage, puis le jeton du pont."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import SessionDep
from app.broker import pairing
from app.broker.messages import PairIn, PairOut, SyncIn, SyncOut
from app.broker.sync import sync as run_sync
from app.core.redis import RedisDep
from app.models import Mt5Bridge
from app.services import audit

router = APIRouter(prefix="/bridge", tags=["pont MT5"])
_bearer = HTTPBearer(auto_error=False)


def current_bridge(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Mt5Bridge:
    """Le pont de ce jeton. Une session de l'application n'ouvre pas ces routes, et le jeton
    du pont n'ouvre qu'elles."""
    found = pairing.bridge_of_token(session, credentials.credentials) if credentials else None
    if found is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Pont inconnu ou revoque")
    return found


CurrentBridge = Annotated[Mt5Bridge, Depends(current_bridge)]


@router.post("/pair", response_model=PairOut)
def pair(body: PairIn, session: SessionDep, redis: RedisDep) -> PairOut:
    """Echange un code d'appairage contre le jeton du pont. Le meme 401 pour un code faux,
    expire ou deja utilise."""
    paired = pairing.pair(session, redis, body.code, datetime.now(UTC))
    if paired is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Code invalide ou expire")
    user_id, token = paired
    audit.record(session, "mt5_paired", user_id)
    session.commit()
    return PairOut(token=token)


@router.post("/sync", response_model=SyncOut)
def sync(bridge: CurrentBridge, body: SyncIn, session: SessionDep, redis: RedisDep) -> SyncOut:
    """Un cycle : l'EA envoie l'etat du compte, chaque seconde."""
    return run_sync(session, redis, bridge, body, datetime.now(UTC))
