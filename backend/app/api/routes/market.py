"""Historique de marche : actifs suivis, symboles disponibles et bougies.

Donnees absentes : 404. Donnees incompletes ou perimees : signalees par
`missing` et `stale` dans chaque historique, pour que le front le dise au lieu
d'afficher un graphique trompeur.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlmodel import col
from sqlmodel import select as sqlmodel_select

from app.api.deps import CurrentUser, SessionDep
from app.models import Asset, Candle
from app.models.base import as_utc
from app.risk.alerts import DEFAULT_THRESHOLDS, late_candles
from app.services.market import (
    CANDLE_DURATIONS,
    Symbol,
    Timeframe,
    active_symbols,
    last_candle_ts,
    read_candles,
)

router = APIRouter(prefix="/market", tags=["market"])


class SymbolInfo(BaseModel):
    symbol: str
    timeframe: str
    first: datetime
    last: datetime
    count: int
    # Bougies absentes entre `first` et `last` : trous pas encore recollectes
    # (source en maintenance, bougie rejetee par le controle qualite).
    missing: int
    # La collecte ne suit plus (meme regle que l'alerte data_stale) : le dernier
    # prix n'est plus d'actualite.
    stale: bool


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


def timeframe_info(
    symbol: str, timeframe: str, first: datetime, last: datetime, count: int, now: datetime
) -> SymbolInfo:
    first, last, step = as_utc(first), as_utc(last), CANDLE_DURATIONS[timeframe]
    expected = round((last - first) / step) + 1
    return SymbolInfo(
        symbol=symbol,
        timeframe=timeframe,
        first=first,
        last=last,
        count=count,
        missing=max(expected - count, 0),
        stale=late_candles(last, step, now) > DEFAULT_THRESHOLDS.stale_after_candles,
    )


def timeframe_infos(session: SessionDep, symbols: list[str]) -> list[SymbolInfo]:
    """Par symbole et unite de temps : premiere et derniere bougie, nombre,
    bougies manquantes et fraicheur."""
    # select de SQLAlchemy : celui de sqlmodel est limite a 4 colonnes.
    sym, tf_col, ts = col(Candle.symbol), col(Candle.timeframe), col(Candle.ts)
    query = (
        select(sym, tf_col, func.min(ts), func.max(ts), func.count())
        .where(sym.in_(symbols))
        .group_by(sym, tf_col)
        .order_by(sym, tf_col)
    )
    now = datetime.now(UTC)
    return [
        timeframe_info(s, tf, first, last, n, now)
        for s, tf, first, last, n in session.execute(query).all()
    ]


@router.get("/symbols", response_model=list[SymbolInfo])
def symbols(_: CurrentUser, session: SessionDep) -> list[SymbolInfo]:
    """Historique disponible des actifs suivis. Un actif desactive n'y figure
    plus, meme si ses bougies restent en base."""
    return timeframe_infos(session, active_symbols(session))


def asset_detail_of(session: SessionDep, asset: Asset) -> AssetDetail:
    latest = session.exec(
        sqlmodel_select(Candle)
        .where(Candle.symbol == asset.symbol)
        .order_by(col(Candle.ts).desc())
        .limit(1)
    ).first()
    return AssetDetail(
        **asset.model_dump(include=set(AssetDetail.model_fields) - {"timeframes"}),
        last_price=latest.close if latest else None,
        last_price_ts=as_utc(latest.ts) if latest else None,
        timeframes=timeframe_infos(session, [asset.symbol]),
    )


@router.get("/assets", response_model=list[AssetDetail])
def assets(_: CurrentUser, session: SessionDep) -> list[AssetDetail]:
    """Actifs suivis (collectes), y compris ceux qui n'ont encore aucune bougie."""
    query = sqlmodel_select(Asset).where(Asset.is_active == True).order_by(col(Asset.symbol))  # noqa: E712
    return [asset_detail_of(session, asset) for asset in session.exec(query)]


@router.get("/assets/{symbol}", response_model=AssetDetail)
def asset_detail(
    _: CurrentUser,
    session: SessionDep,
    symbol: Symbol,
) -> AssetDetail:
    """Detail d'un actif suivi : identite, dernier prix, historique disponible.

    404 si l'actif n'est pas dans la table des actifs suivis.
    """
    asset = session.exec(sqlmodel_select(Asset).where(Asset.symbol == symbol)).first()
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Actif inconnu : {symbol}")
    return asset_detail_of(session, asset)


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
    if not rows and last_candle_ts(session, symbol, timeframe) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Aucune bougie {timeframe} pour {symbol}")
    return [
        CandleOut(
            ts=as_utc(c.ts), **c.model_dump(include={"open", "high", "low", "close", "volume"})
        )
        for c in rows
    ]
