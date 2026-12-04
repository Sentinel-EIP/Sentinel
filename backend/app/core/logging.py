"""Journaux : une ligne JSON par evenement, sur la sortie standard.

structlog (journaux de l'application) et la bibliotheque standard (uvicorn,
Celery, SQLAlchemy, alembic...) passent par le meme rendu JSON :
structlog.stdlib.ProcessorFormatter, la methode documentee par structlog.
Les variables liees par structlog.contextvars (request_id d'une requete HTTP,
voir request_id_middleware) sont ajoutees a chaque ligne.
"""

import logging
import re
import sys
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
from fastapi import Request, Response

from app.core.config import get_settings

REQUEST_ID_HEADER = "X-Request-ID"
# Identifiant fourni par le proxy (nginx $request_id : 32 caracteres hexa) ou
# par un client : repris tel quel s'il est court et sans caractere special,
# sinon remplace (il finit dans chaque ligne de journal).
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

# Journaux de serveurs qui posent leurs propres handlers (uvicorn en dev) :
# ramenes vers le handler JSON de la racine.
_SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


def configure_logging() -> None:
    level = getattr(logging, get_settings().LOG_LEVEL.upper(), logging.INFO)
    shared: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    structlog.configure(
        processors=[
            *shared,
            structlog.processors.StackInfoRenderer(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.make_filtering_bound_logger(level),
        cache_logger_on_first_use=True,
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                structlog.processors.JSONRenderer(),
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in _SERVER_LOGGERS:
        server_logger = logging.getLogger(name)
        server_logger.handlers = []
        server_logger.propagate = True


def request_id(value: str | None) -> str:
    """L'identifiant recu s'il est sur, sinon un nouveau."""
    if value and _REQUEST_ID.match(value):
        return value
    return uuid.uuid4().hex


async def request_id_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Lie un identifiant a la requete : present dans chaque ligne de journal
    qu'elle produit, et renvoye dans l'en-tete X-Request-ID (le front peut
    l'afficher dans un message d'erreur, un testeur le citer)."""
    rid = request_id(request.headers.get(REQUEST_ID_HEADER))
    # Pas de remise a zero en sortie : le gestionnaire des erreurs 500, appele
    # plus haut dans la pile, journalise encore avec cet identifiant. Chaque
    # requete tourne dans sa propre copie du contexte.
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=rid)
    response = await call_next(request)
    response.headers[REQUEST_ID_HEADER] = rid
    return response


def current_request_id() -> str | None:
    value = structlog.contextvars.get_contextvars().get("request_id")
    return value if isinstance(value, str) else None


# Nom fixe : sans lui, LoggerFactory nommerait le journal d'apres le premier
# module appelant, puis le garderait pour tous (cache_logger_on_first_use).
log = structlog.get_logger("sentinel")
