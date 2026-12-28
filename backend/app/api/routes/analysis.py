"""Analyses IA : calcul a la demande et historique des resultats.

Les sorties ne portent aucune direction de prix ni signal achat / vente
(docs/ECARTS.md, E10) : amplitude, confiance, fiabilite mesuree, explication.
"""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.core.errors import ApiError
from app.core.logging import log
from app.models import AiResult
from app.models.base import as_utc
from app.risk.alerts import DEFAULT_THRESHOLDS, late_candles
from app.services import audit, ml_client
from app.services.market import CANDLE_DURATIONS, Symbol, Timeframe, read_candles

router = APIRouter(prefix="/analysis", tags=["analysis"])

HISTORY = 500  # bougies envoyees au modele
MIN_CANDLES = 31


class VolatilityRequest(BaseModel):
    symbol: Symbol
    timeframe: Timeframe = "1h"
    horizon_hours: int = Field(default=4, ge=1, le=168)
    confidence: float = Field(default=0.8, ge=0.5, le=0.99)


class AiResultOut(BaseModel):
    id: int
    kind: str
    symbol: str
    model_version: str
    confidence: float
    reliability: float | None
    explanation: str
    value: dict[str, Any]
    created_at: datetime


@router.post("/volatility", response_model=AiResultOut, status_code=status.HTTP_201_CREATED)
def run_volatility(body: VolatilityRequest, user: CurrentUser, session: SessionDep) -> AiResult:
    """Cone de volatilite sur les dernieres bougies stockees, enregistre.

    404 sans aucune bougie ; 409 si l'historique est trop court, ou perime (la
    collecte ne suit plus, meme regle que l'alerte data_stale) : le cone serait
    presente comme la fourchette des prochaines heures alors qu'il part d'un
    vieux prix.
    """
    candles = read_candles(session, body.symbol, body.timeframe, HISTORY)
    if not candles:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"Aucune bougie {body.timeframe} pour {body.symbol}"
        )
    if len(candles) < MIN_CANDLES:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Historique insuffisant : {len(candles)} bougies, {MIN_CANDLES} minimum",
        )
    step = CANDLE_DURATIONS[body.timeframe]
    as_of = as_utc(candles[-1].ts)
    late = late_candles(as_of, step, datetime.now(UTC))
    if late > DEFAULT_THRESHOLDS.stale_after_candles:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Donnees perimees : derniere bougie {body.timeframe} du"
            f" {as_of:%Y-%m-%d %H:%M} UTC, {late:.0f} bougies de retard",
        )
    closes = [c.close for c in candles]
    user_id = user.id
    # Rend la connexion au pool avant l'appel ML (jusqu'a 10 s) : un service ML
    # lent ne doit pas epuiser les connexions des autres routes. La session en
    # reprend une pour l'enregistrement.
    session.close()
    try:
        cone = ml_client.volatility_cone(
            body.symbol,
            closes,
            body.horizon_hours,
            step.total_seconds() / 3600,
            body.confidence,
        )
    except ml_client.MLUnavailableError as exc:
        log.warning("analysis.ml_unavailable", error=str(exc))
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Service d'analyse indisponible"
        ) from exc
    except ml_client.MLRejectedError as exc:
        detail = {"loc": ["body"], "message": str(exc), "type": "rejected"}
        raise ApiError(422, "validation_error", str(exc), [detail]) from exc

    result = AiResult(
        kind="volatility_cone",
        symbol=body.symbol,
        model_version=cone.model_version,
        confidence=cone.confidence,
        reliability=cone.reliability,
        explanation=cone.explanation,
        value=cone.model_dump(exclude={"model_version", "confidence", "reliability", "explanation"})
        | {"timeframe": body.timeframe, "as_of": as_of.isoformat()},
        requested_by=user_id,
    )
    session.add(result)
    audit.record(
        session, "volatility_analysis", user_id, symbol=body.symbol, timeframe=body.timeframe
    )
    try:
        session.commit()
    except IntegrityError as exc:  # compte supprime pendant l'analyse
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session terminee") from exc
    session.refresh(result)
    return result


@router.get("/results", response_model=list[AiResultOut])
def results(
    user: CurrentUser,
    session: SessionDep,
    symbol: Symbol | None = None,
    kind: str | None = Query(None, max_length=32, pattern="^[A-Za-z0-9_]*$"),
    limit: int = Query(20, ge=1, le=200),
) -> list[AiResult]:
    """Derniers resultats de l'utilisateur connecte, du plus recent au plus ancien."""
    query = select(AiResult).where(AiResult.requested_by == user.id)
    if symbol:
        query = query.where(AiResult.symbol == symbol)
    if kind:
        query = query.where(AiResult.kind == kind)
    query = query.order_by(col(AiResult.created_at).desc(), col(AiResult.id).desc()).limit(limit)
    return list(session.exec(query))
