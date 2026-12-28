"""Appairage : relier un MetaTrader a un compte Sentinel (docs/PONT-MT5.md, partie 3).

Le code vit dans Redis, qui l'efface au bout de 10 minutes. Le jeton obtenu en echange n'est
stocke que sous forme d'empreinte. Les fonctions n'appellent pas commit : l'appelant valide
la transaction."""

import secrets
from datetime import datetime, timedelta

from redis import Redis
from sqlalchemy import update
from sqlmodel import Session, col, select

from app.broker import live
from app.core.security import new_token, token_hash
from app.models import Mt5Bridge, User
from app.services.portfolio import lock_user

CODE_LIFETIME = timedelta(minutes=10)
# Sans 0, O, 1, I ni L : le trader recopie ce code a la main dans MetaTrader.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 8  # 31^8 : 850 milliards de codes


def random_code(length: int) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def _code_key(digest: str) -> str:
    return f"mt5:pairing:code:{digest}"


def _latest_key(user_id: int) -> str:
    return f"mt5:pairing:latest:{user_id}"


def create_code(redis: Redis, user_id: int) -> str:
    """Un code a usage unique. Il remplace celui que le trader aurait demande juste avant."""
    code = random_code(CODE_LENGTH)
    digest = token_hash(code)
    with redis.pipeline() as pipe:
        pipe.set(_code_key(digest), user_id, ex=CODE_LIFETIME)
        pipe.set(_latest_key(user_id), digest, ex=CODE_LIFETIME)
        pipe.execute()
    return f"{code[:4]}-{code[4:]}"


def cancel_code(redis: Redis, user_id: int) -> None:
    redis.delete(_latest_key(user_id))


def _consume_code(redis: Redis, typed: str) -> int | None:
    """Le trader de ce code, ou None s'il est faux, expire, deja utilise ou remplace.
    GETDEL lit et efface d'un coup : deux EA qui l'envoient ensemble n'ont qu'un jeton."""
    digest = token_hash("".join(c for c in typed.upper() if c.isalnum()))
    owner = redis.getdel(_code_key(digest))
    if owner is None:
        return None
    user_id = int(str(owner))
    return user_id if redis.get(_latest_key(user_id)) == digest else None


def pair(session: Session, redis: Redis, code: str, now: datetime) -> tuple[int, str] | None:
    """Echange un code contre le jeton du pont, et revoque le pont precedent. Rend le trader
    et le jeton, ou None si le code ne vaut rien."""
    user_id = _consume_code(redis, code)
    if user_id is None:
        return None
    lock_user(session, user_id)
    if not session.get_one(User, user_id).is_active:
        return None
    revoke_bridge(session, redis, user_id, now)
    token = new_token()
    session.add(Mt5Bridge(user_id=user_id, token_hash=token_hash(token), paired_at=now))
    return user_id, token


def active_bridge(session: Session, user_id: int) -> Mt5Bridge | None:
    query = select(Mt5Bridge).where(
        Mt5Bridge.user_id == user_id, col(Mt5Bridge.revoked_at).is_(None)
    )
    return session.exec(query).one_or_none()


def bridge_of_token(session: Session, token: str) -> Mt5Bridge | None:
    """Le pont de ce jeton. None s'il est inconnu, revoque, ou si le compte est desactive."""
    query = (
        select(Mt5Bridge)
        .join(User, col(User.id) == col(Mt5Bridge.user_id))
        .where(
            Mt5Bridge.token_hash == token_hash(token),
            col(Mt5Bridge.revoked_at).is_(None),
            col(User.is_active).is_(True),
        )
    )
    return session.exec(query).one_or_none()


def revoke_bridge(session: Session, redis: Redis, user_id: int, now: datetime) -> None:
    """Son jeton n'ouvre plus rien, des l'appel suivant de l'EA. L'appelant tient le verrou du
    trader : un message en cours de traitement ne remet pas l'ancien etat."""
    live.forget(redis, user_id)
    session.execute(
        update(Mt5Bridge)
        .where(col(Mt5Bridge.user_id) == user_id, col(Mt5Bridge.revoked_at).is_(None))
        .values(revoked_at=now)
    )
