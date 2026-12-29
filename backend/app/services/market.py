"""Historique de marche : collecte des bougies Binance et lecture.

Collecte idempotente : chaque passage reprend apres la derniere bougie stockee
(ou charge MARKET_BACKFILL_DAYS jours au premier passage) et ecrase une bougie
deja presente. Seules les bougies cloturees et valides sont gardees. Un passage
recollecte aussi les trous au milieu de l'historique (MAX_GAPS au plus).
"""

import math
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

import httpx
from pydantic import Field, StringConstraints
from sqlalchemy.dialects import postgresql, sqlite
from sqlmodel import Session, col, func, select
from sqlmodel.sql.expression import SelectOfScalar

from app.core.logging import log
from app.models import Asset, Candle
from app.models.base import as_utc

SOURCE = "binance"

# Symbole d'un actif (ex. BTCUSDC) : seul format accepte par les routes, en
# parametre de requete, de chemin ou dans un corps JSON.
Symbol = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]{2,20}$"), Field(examples=["BTCUSDC"])]
# Unites de temps connues : les seules que les routes acceptent et que la
# collecte peut suivre (MARKET_TIMEFRAMES est verifie au demarrage). 4h n'est pas
# collecte par defaut : l'ajouter a MARKET_TIMEFRAMES suffit. Une unite ajoutee a
# TIMEFRAMES l'est aussi a Timeframe (verifie par les tests).
Timeframe = Literal["1h", "4h", "1d"]
CANDLE_DURATIONS: dict[str, timedelta] = {
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "1d": timedelta(days=1),
}
# Une bougie a peine fermee attend le passage suivant : si l'horloge du serveur avance, elle est
# encore ouverte chez Binance, et une bougie enregistree n'est plus relue.
CLOSE_MARGIN = timedelta(minutes=1)
PAGE_SIZE = 1000  # maximum de l'API klines
MAX_PAGES = 20  # par symbole et par passage : borne la duree d'un passage
MAX_GAPS = 5  # trous recollectes par symbole et par passage

# Echecs de collecte : reseau, limite d'appels (429) et erreurs serveur sont
# reessayes, avec une attente doublee a chaque essai. Une autre erreur (symbole
# inconnu...) remonte tout de suite : reessayer ne la corrigerait pas.
MAX_TRIES = 3
RETRY_DELAY = 1.0  # secondes
MAX_RETRY_AFTER = 30.0  # plafond du Retry-After de Binance
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
# Reponses qui arretent tout le passage de collecte (worker.collect_candles), pas
# seulement le symbole : continuer d'appeler Binance aggraverait la situation.
# 418 : IP bannie (apres des 429 ignores) ; insister allonge le bannissement.
# 429 encore present apres MAX_TRIES : insister mene au 418.
# 451 : acces refuse depuis le pays du serveur ; tous les symboles le seront.
STOP_PASS_STATUS = {418, 429, 451}


def to_ms(ts: datetime) -> int:
    return int(as_utc(ts).timestamp() * 1000)


def active_symbols_query(source: str = SOURCE) -> SelectOfScalar[str]:
    """Symboles a collecter : actifs suivis et actifs, de cette source."""
    return select(Asset.symbol).where(Asset.is_active == True, Asset.source == source)  # noqa: E712


def active_symbols(session: Session, source: str = SOURCE) -> list[str]:
    return list(session.exec(active_symbols_query(source).order_by(Asset.symbol)).all())


def parse_klines(
    symbol: str, timeframe: str, rows: Sequence[Sequence[Any]], now: datetime
) -> list[Candle]:
    """Lignes de /api/v3/klines -> bougies cloturees depuis CLOSE_MARGIN au moins."""
    now_ms = to_ms(now - CLOSE_MARGIN)
    return [
        Candle(
            symbol=symbol,
            timeframe=timeframe,
            ts=datetime.fromtimestamp(int(r[0]) / 1000, UTC),
            open=float(r[1]),
            high=float(r[2]),
            low=float(r[3]),
            close=float(r[4]),
            volume=float(r[5]),
            source=SOURCE,
            collected_at=now,
        )
        for r in rows
        if int(r[6]) < now_ms
    ]


def rejection_reason(candle: Candle) -> str | None:
    """Raison du rejet d'une bougie incoherente, ou None si elle est valide.

    Aucun rejet sur l'ecart de prix avec la bougie precedente : un vrai krach
    doit rester visible dans un outil de risque."""
    c = candle
    # D'abord : avec NaN, les comparaisons qui suivent sont toutes fausses.
    if not all(map(math.isfinite, (c.open, c.high, c.low, c.close, c.volume))):
        return "valeur_non_finie"
    if min(c.open, c.high, c.low, c.close) <= 0:
        return "prix_negatif_ou_nul"
    if c.volume < 0:
        return "volume_negatif"
    if c.high < c.low:
        return "high_inferieur_a_low"
    if not (c.low <= c.open <= c.high and c.low <= c.close <= c.high):
        return "ouverture_ou_cloture_hors_bornes"
    return None


def keep_valid_candles(candles: Sequence[Candle]) -> list[Candle]:
    """Garde les bougies valides ; chaque rejet est journalise avec sa raison.

    Une bougie rejetee laisse un trou : il sera recollecte aux passages suivants,
    et accepte des que la source renvoie une valeur correcte.
    """
    kept: list[Candle] = []
    for candle in candles:
        reason = rejection_reason(candle)
        if reason is None:
            kept.append(candle)
        else:
            log.warning(
                "market.candle_rejected",
                symbol=candle.symbol,
                timeframe=candle.timeframe,
                ts=as_utc(candle.ts).isoformat(),
                reason=reason,
            )
    return kept


def upsert_candles(session: Session, candles: Sequence[Candle]) -> int:
    if not candles:
        return 0
    dialect = session.get_bind().dialect.name
    insert = postgresql.insert if dialect == "postgresql" else sqlite.insert
    rows = [c.model_dump() for c in candles]
    stmt = insert(Candle).values(rows)
    updated = ("open", "high", "low", "close", "volume", "source", "collected_at")
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "timeframe", "ts"],
        set_={k: stmt.excluded[k] for k in updated},
    )
    session.execute(stmt)
    session.commit()
    return len(rows)


def last_candle_ts(session: Session, symbol: str, timeframe: str) -> datetime | None:
    query = select(func.max(Candle.ts)).where(
        Candle.symbol == symbol, Candle.timeframe == timeframe
    )
    ts = session.exec(query).one()
    return as_utc(ts) if ts else None


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return min(float(response.headers["Retry-After"]), MAX_RETRY_AFTER)
    except (KeyError, ValueError):
        return None


def fetch_klines(
    client: httpx.Client,
    symbol: str,
    timeframe: str,
    start: datetime,
    end: datetime | None = None,
) -> list[list[Any]]:
    params: dict[str, Any] = {
        "symbol": symbol,
        "interval": timeframe,
        "startTime": to_ms(start),
        "limit": PAGE_SIZE,
    }
    if end is not None:
        params["endTime"] = to_ms(end)
    for attempt in range(1, MAX_TRIES + 1):
        last_try = attempt == MAX_TRIES
        wait = RETRY_DELAY * 2 ** (attempt - 1)
        try:
            response = client.get("/api/v3/klines", params=params)
        except httpx.TransportError as exc:
            if last_try:
                raise
            error = type(exc).__name__
        else:
            if response.status_code not in RETRYABLE_STATUS or last_try:
                response.raise_for_status()
                rows: list[list[Any]] = response.json()
                return rows
            error = f"http {response.status_code}"
            wait = _retry_after(response) or wait
        log.info("market.fetch_retry", symbol=symbol, attempt=attempt, error=error, wait=wait)
        time.sleep(wait)
    raise AssertionError("inaccessible")  # pragma: no cover


def store_klines(
    session: Session, symbol: str, timeframe: str, rows: Sequence[Sequence[Any]], now: datetime
) -> tuple[int, list[Candle]]:
    """Analyse, controle et enregistre une page. Renvoie (ecrites, gardees)."""
    candles = keep_valid_candles(parse_klines(symbol, timeframe, rows, now))
    return upsert_candles(session, candles), candles


def find_gaps(
    session: Session, symbol: str, timeframe: str, since: datetime
) -> list[tuple[datetime, datetime]]:
    """Trous au milieu de l'historique depuis `since` : (premiere, derniere) bougie
    manquante. Avant la premiere bougie stockee, ce n'est pas un trou."""
    step = CANDLE_DURATIONS[timeframe]
    query = (
        select(Candle.ts)
        .where(Candle.symbol == symbol, Candle.timeframe == timeframe, Candle.ts >= since)
        .order_by(col(Candle.ts))
    )
    gaps: list[tuple[datetime, datetime]] = []
    previous: datetime | None = None
    for ts in map(as_utc, session.exec(query).all()):
        if previous is not None and ts - previous > step:
            gaps.append((previous + step, ts - step))
        previous = ts
    return gaps


def fill_gaps(
    session: Session,
    client: httpx.Client,
    symbol: str,
    timeframe: str,
    now: datetime,
    backfill_days: int,
) -> int:
    """Recollecte les trous (une page chacun, MAX_GAPS au plus) : un trou plus
    long ou en surnombre est fini aux passages suivants. Un trou que la source
    ne comble pas (maintenance Binance) est redemande a chaque passage, pour un
    cout borne par MAX_GAPS.

    Les MAX_GAPS trous les plus RECENTS d'abord : ce sont ceux que l'analyse lit.
    Pris parmi les plus anciens, des trous permanents (maintenance Binance)
    occuperaient toutes les places et un trou recent attendrait jusqu'a 90 jours
    (MARKET_BACKFILL_DAYS) avant d'etre recolle."""
    written = 0
    since = now - timedelta(days=backfill_days)
    for start, end in find_gaps(session, symbol, timeframe, since)[-MAX_GAPS:]:
        rows = fetch_klines(client, symbol, timeframe, start, end)
        written += store_klines(session, symbol, timeframe, rows, now)[0]
        log.info("market.gap_filled", symbol=symbol, timeframe=timeframe, start=start.isoformat())
    return written


def collect_symbol(
    session: Session,
    client: httpx.Client,
    symbol: str,
    timeframe: str,
    now: datetime,
    backfill_days: int,
) -> int:
    """Charge les bougies manquantes d'un symbole. Renvoie le nombre ecrit."""
    if timeframe not in CANDLE_DURATIONS:
        raise ValueError(f"timeframe inconnu : {timeframe} ({', '.join(CANDLE_DURATIONS)})")
    step = CANDLE_DURATIONS[timeframe]
    last = last_candle_ts(session, symbol, timeframe)
    start = last + step if last else now - timedelta(days=backfill_days)
    written = 0
    for _ in range(MAX_PAGES):
        rows = fetch_klines(client, symbol, timeframe, start)
        count, candles = store_klines(session, symbol, timeframe, rows, now)
        written += count
        if len(rows) < PAGE_SIZE or not candles:
            break
        start = candles[-1].ts + step
    return written + fill_gaps(session, client, symbol, timeframe, now, backfill_days)


def read_candles(
    session: Session, symbol: str, timeframe: str, limit: int, end: datetime | None = None
) -> list[Candle]:
    """Les `limit` dernieres bougies avant `end`, dans l'ordre chronologique."""
    query = select(Candle).where(Candle.symbol == symbol, Candle.timeframe == timeframe)
    if end is not None:
        query = query.where(Candle.ts <= end)
    rows = session.exec(query.order_by(col(Candle.ts).desc()).limit(limit)).all()
    return list(reversed(rows))
