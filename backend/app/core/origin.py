"""Controle de l'origine des requetes qui modifient quelque chose (CSRF).

Le cookie de session part avec toute requete vers l'API. SameSite=Lax bloque
deja les POST venus d'un autre site ; ce controle ajoute une seconde barriere :
une requete POST, PUT, PATCH ou DELETE dont l'en-tete Origin n'est pas
l'application (APP_URL ou API_CORS_ORIGINS) est refusee. Sans en-tete Origin
(client hors navigateur, comme curl ou le pont MT5), elle passe : un navigateur
envoie toujours Origin sur ces methodes.
"""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from app.core.config import get_settings
from app.core.errors import error_response

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


async def check_origin(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    origin = request.headers.get("origin")
    if (
        request.method in UNSAFE
        and origin is not None
        and origin not in get_settings().allowed_origins
    ):
        return error_response(403, "forbidden", "Origine de la requete refusee")
    return await call_next(request)
