"""MetaTrader 5 vu par l'application : relier son terminal, lire son etat (docs/API.md,
partie 8). L'Expert Advisor, lui, passe par /bridge (routes/bridge.py)."""

from datetime import UTC, datetime

from fastapi import APIRouter, status
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep, user_id_of
from app.broker import pairing
from app.core.redis import RedisDep
from app.models.base import as_utc
from app.services import audit

router = APIRouter(prefix="/mt5", tags=["mt5"])


class PairingCodeOut(BaseModel):
    code: str
    expires_at: datetime


class BridgeOut(BaseModel):
    paired: bool
    paired_at: datetime | None


@router.post("/pairing-code", response_model=PairingCodeOut, status_code=status.HTTP_201_CREATED)
def create_pairing_code(user: CurrentUser, redis: RedisDep) -> PairingCodeOut:
    """Un code a saisir dans MetaTrader, valable 10 minutes et une seule fois. Le pont deja
    relie continue de marcher tant que ce code n'a pas servi."""
    code = pairing.create_code(redis, user_id_of(user))
    return PairingCodeOut(code=code, expires_at=datetime.now(UTC) + pairing.CODE_LIFETIME)


@router.get("/bridge", response_model=BridgeOut)
def bridge(user: CurrentUser, session: SessionDep) -> BridgeOut:
    """Un MetaTrader est-il relie a ce compte ?"""
    found = pairing.active_bridge(session, user_id_of(user))
    return BridgeOut(paired=found is not None, paired_at=as_utc(found.paired_at) if found else None)


@router.delete("/bridge", status_code=status.HTTP_204_NO_CONTENT)
def revoke(user: CurrentUser, session: SessionDep, redis: RedisDep) -> None:
    """Deconnecte MetaTrader : son jeton et un code en attente ne servent plus."""
    uid = user_id_of(user)
    pairing.cancel_code(redis, uid)
    if pairing.active_bridge(session, uid) is not None:
        pairing.revoke_bridge(session, uid, datetime.now(UTC))
        audit.record(session, "mt5_revoked", uid)
        session.commit()
