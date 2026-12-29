"""Routes appelees par l'Expert Advisor « Sentinel Bridge » (docs/PONT-MT5.md). Ni cookie ni
session : un code d'appairage, puis le jeton du pont."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from app.api.deps import SessionDep
from app.broker import pairing
from app.broker.messages import PairIn, PairOut
from app.core.redis import RedisDep
from app.services import audit

router = APIRouter(prefix="/bridge", tags=["pont MT5"])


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
