"""Format d'erreur unique de l'API.

Toute erreur renvoie {"error": {"code": ..., "message": ...}} (plus "details"
pour une requete invalide), decrit dans l'OpenAPI par ErrorOut. Une exception
non prevue devient une 500 sans detail interne : la trace part dans les logs,
jamais dans la reponse. Une base injoignable devient une 503 : le client peut
reessayer.
"""

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import REQUEST_ID_HEADER, current_request_id, log


class ErrorDetail(BaseModel):
    loc: list[str | int]
    message: str
    type: str


class ErrorBody(BaseModel):
    code: str  # derive du statut HTTP (not_found, conflict...), ou precis (ApiError)
    message: str
    # Requete invalide (422) : la liste des champs refuses. Refus du gilet (409) :
    # le controle complet.
    details: list[ErrorDetail] | dict[str, Any] | None = None


class ErrorOut(BaseModel):
    error: ErrorBody


class ApiError(StarletteHTTPException):
    """Erreur avec un `code` precis, quand le statut HTTP ne suffit pas au front :
    risk_blocked et risk_warning sont deux 409 differentes."""

    def __init__(self, status_code: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(status_code, message)
        self.code = code
        self.details = details


def invalid_field(field: str, message: str) -> ApiError:
    """Un champ du corps refuse par une regle que son type ne sait pas dire. Meme
    forme qu'une requete invalide ordinaire."""
    detail = {"loc": ["body", field], "message": message, "type": "out_of_bounds"}
    return ApiError(422, "validation_error", "Requete invalide", [detail])


# Reponse « default » de chaque route dans l'OpenAPI : toute erreur a ce format.
# Elle remplace aussi la 422 que FastAPI documente sinon avec son propre schema
# (HTTPValidationError), que l'API ne renvoie jamais.
ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    "default": {"model": ErrorOut, "description": "Erreur (401, 403, 404, 409, 422, 503...)"}
}


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse(
        {"error": error}, status_code=status_code, headers=dict(headers) if headers else None
    )


def status_code_name(status_code: int) -> str:
    """404 -> not_found ; code inconnu -> http_<code>."""
    try:
        return HTTPStatus(status_code).phrase.lower().replace(" ", "_").replace("-", "_")
    except ValueError:
        return f"http_{status_code}"


# Starlette type les gestionnaires en (Request, Exception) : chacun n'est
# enregistre que pour son type d'exception, d'ou le cast.
async def http_error(_: Request, error: Exception) -> JSONResponse:
    exc = cast(StarletteHTTPException, error)
    if isinstance(exc, ApiError):
        return error_response(exc.status_code, exc.code, str(exc.detail), exc.details)
    return error_response(
        exc.status_code,
        status_code_name(exc.status_code),
        str(exc.detail),
        headers=exc.headers,
    )


async def validation_error(_: Request, error: Exception) -> JSONResponse:
    exc = cast(RequestValidationError, error)
    details = [
        {"loc": list(e.get("loc", ())), "message": e.get("msg", ""), "type": e.get("type", "")}
        for e in exc.errors()
    ]
    return error_response(422, "validation_error", "Requete invalide", jsonable_encoder(details))


async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    log.error(
        "api.unexpected_error",
        method=request.method,
        path=request.url.path,
        error=type(exc).__name__,
        exc_info=exc,
    )
    # Cette reponse ne repasse pas par request_id_middleware : l'identifiant,
    # que le testeur peut citer, est ajoute ici.
    rid = current_request_id()
    headers = {REQUEST_ID_HEADER: rid} if rid else None
    return error_response(500, "internal_error", "Erreur interne", headers=headers)


async def database_unavailable(request: Request, exc: Exception) -> JSONResponse:
    """Base arretee, connexion perdue ou pool sature : passager, donc 503."""
    log.warning(
        "api.database_unavailable",
        method=request.method,
        path=request.url.path,
        error=type(exc).__name__,
    )
    return error_response(
        503,
        "service_unavailable",
        "Base de donnees indisponible, reessayez dans un instant",
        headers={"Retry-After": "5"},
    )


async def redis_unavailable(request: Request, exc: Exception) -> JSONResponse:
    """Redis arrete ou injoignable : passager, comme une base arretee."""
    log.warning(
        "api.redis_unavailable",
        method=request.method,
        path=request.url.path,
        error=type(exc).__name__,
    )
    return error_response(
        503,
        "service_unavailable",
        "Service momentanement indisponible, reessayez dans un instant",
        headers={"Retry-After": "5"},
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(OperationalError, database_unavailable)
    app.add_exception_handler(PoolTimeoutError, database_unavailable)
    app.add_exception_handler(RedisError, redis_unavailable)
    app.add_exception_handler(Exception, unexpected_error)
