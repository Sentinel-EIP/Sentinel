"""Historique de marche : symboles disponibles, detail d'un actif et bougies."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlmodel import col
from sqlmodel import select as sqlmodel_select

from app.api.deps import CurrentUser, SessionDep
from app.models import Asset, Candle
from app.services.market import as_utc, last_ts, read_candles

router = APIRouter(prefix="/market", tags=["market"])

Symbol = Annotated[str, Query(pattern=r"^[A-Z0-9]{2,20}$", examples=["BTCEUR"])]
Timeframe = Literal["1m", "15m", "1h", "4h", "1d"]


class SymbolInfo(BaseModel):
    symbol: str
    timeframe: str
    first: datetime
    last: datetime
    count: int


class AssetDetail(BaseModel):
    symbol: str
    base: str
    quote: str
    name: str
    type: str
    source: str
    is_active: bool
    # Cloture de la bougie la plus recente, toutes unites de temps confondues ;
    # None tant que rien n'a ete collecte.
    last_price: float | None
    last_price_ts: datetime | None
    timeframes: list[SymbolInfo]


class CandleOut(BaseModel):
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


def timeframe_infos(session: SessionDep, symbol: str | None = None) -> list[SymbolInfo]:
    """Par symbole et unite de temps : premiere et derniere bougie, nombre."""
    # select de SQLAlchemy : celui de sqlmodel est limite a 4 colonnes.
    sym, tf_col, ts = col(Candle.symbol), col(Candle.timeframe), col(Candle.ts)
    query = (
        select(sym, tf_col, func.min(ts), func.max(ts), func.count())
        .group_by(sym, tf_col)
        .order_by(sym, tf_col)
    )
    if symbol is not None:
        query = query.where(sym == symbol)
    return [
        SymbolInfo(symbol=s, timeframe=tf, first=as_utc(first), last=as_utc(last), count=n)
        for s, tf, first, last, n in session.execute(query).all()
    ]


@router.get("/symbols", response_model=list[SymbolInfo])
def symbols(_: CurrentUser, session: SessionDep) -> list[SymbolInfo]:
    return timeframe_infos(session)


@router.get("/assets/{symbol}", response_model=AssetDetail)
def asset_detail(
    _: CurrentUser,
    session: SessionDep,
    symbol: Annotated[str, Path(pattern=r"^[A-Z0-9]{2,20}$", examples=["BTCEUR"])],
) -> AssetDetail:
    """Detail d'un actif suivi : identite, dernier prix, historique disponible.

    404 si l'actif n'est pas dans la table des actifs suivis.
    """
    asset = session.exec(sqlmodel_select(Asset).where(Asset.symbol == symbol)).first()
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Actif inconnu : {symbol}")
    latest = session.exec(
        sqlmodel_select(Candle).where(Candle.symbol == symbol).order_by(col(Candle.ts).desc())
    ).first()
    return AssetDetail(
        **asset.model_dump(include=set(AssetDetail.model_fields) - {"timeframes"}),
        last_price=latest.close if latest else None,
        last_price_ts=as_utc(latest.ts) if latest else None,
        timeframes=timeframe_infos(session, symbol),
    )


@router.get("/candles", response_model=list[CandleOut])
def candles(
    _: CurrentUser,
    session: SessionDep,
    symbol: Symbol,
    timeframe: Timeframe = "1h",
    limit: int = Query(500, ge=1, le=1000),
    end: datetime | None = None,
) -> list[CandleOut]:
    """Les `limit` dernieres bougies (avant `end` si fourni), ordre chronologique.

    404 si le symbole n'a jamais ete collecte dans cette unite de temps. Une
    liste vide reste possible si `end` precede la premiere bougie.
    """
    rows = read_candles(session, symbol, timeframe, limit, end)
    if not rows and last_ts(session, symbol, timeframe) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Aucune bougie {timeframe} pour {symbol}")
    return [
        CandleOut(
            ts=as_utc(c.ts), **c.model_dump(include={"open", "high", "low", "close", "volume"})
        )
        for c in rows
    ]
