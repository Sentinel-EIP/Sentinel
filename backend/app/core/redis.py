"""Connexion a Redis des routes HTTP (synchrones)."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from redis import Redis

from app.core.config import get_settings


def get_redis() -> Iterator[Redis]:
    # Delai court : un Redis bloque ne doit pas bloquer la route.
    redis = Redis.from_url(
        get_settings().redis_url,
        socket_timeout=3,
        socket_connect_timeout=3,
        decode_responses=True,
    )
    try:
        yield redis
    finally:
        redis.close()


RedisDep = Annotated[Redis, Depends(get_redis)]
