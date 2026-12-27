"""Taches de fond (Celery) : collecte periodique des bougies Binance.

Le service `scheduler` (celery beat) declenche la collecte tous les quarts
d'heure ; le service `worker` l'execute. Aucun resultat de tache n'est relu :
pas de backend de resultats, Redis ne sert que de file d'attente.
"""

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx
from celery import Celery
from celery.exceptions import SoftTimeLimitExceeded
from celery.schedules import crontab
from celery.signals import setup_logging, worker_ready

from app.core.config import get_settings
from app.core.logging import configure_logging, log
from app.core.sentry import init_sentry

if TYPE_CHECKING:
    from sqlmodel import Session

settings = get_settings()
configure_logging()
init_sentry()


@setup_logging.connect
def keep_json_logging(**_: Any) -> None:
    """Sans ce recepteur, Celery remplace les handlers de la racine par son
    format texte : ses journaux passent ainsi par le meme rendu JSON."""
    configure_logging()


COLLECT_EVERY = 15 * 60  # secondes
# Un passage normal dure quelques secondes. Une tache bloquee (Binance tres lent,
# verrou en base) est interrompue avant le passage suivant, et une tache restee
# en file plus d'une periode (worker arrete) est abandonnee : la suivante la
# remplace, sans rafale de passages au redemarrage.
COLLECT_SOFT_LIMIT = 10 * 60
COLLECT_HARD_LIMIT = 12 * 60
COLLECT_EXPIRES = 14 * 60

celery_app = Celery("sentinel", broker=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,  # un worker qui meurt ne perd pas la tache
    worker_prefetch_multiplier=1,
    beat_schedule={
        # Bougies 1h : un passage tous les quarts d'heure suffit a rester a jour.
        "collect-candles": {
            "task": "sentinel.collect_candles",
            "schedule": float(COLLECT_EVERY),
            "options": {"expires": COLLECT_EXPIRES},
        },
        # Sessions et liens de reinitialisation expires : une fois par jour.
        "purge-expired": {"task": "sentinel.purge_expired", "schedule": crontab(hour=3, minute=0)},
    },
)


@worker_ready.connect
def collect_on_start(**_: Any) -> None:
    """Premiere collecte des le demarrage du worker, sans attendre le planificateur."""
    celery_app.send_task("sentinel.collect_candles", expires=COLLECT_EXPIRES)


@celery_app.task(
    name="sentinel.collect_candles",
    soft_time_limit=COLLECT_SOFT_LIMIT,
    time_limit=COLLECT_HARD_LIMIT,
)
def collect_candles() -> dict[str, int]:
    """Collecte chaque actif suivi (table `assets`) dans chaque timeframe configure.

    Un symbole en erreur (Binance indisponible, symbole inconnu) n'empeche pas
    les autres : l'erreur est journalisee (avec le code HTTP), le prochain
    passage reprend. Sauf IP bannie ou pays refuse (_collect_all). Au-dela
    de COLLECT_SOFT_LIMIT, le passage s'arrete ; au suivant, chaque symbole
    repart de sa derniere bougie stockee.
    """
    # Imports differes : le scheduler importe ce module sans acces a la base.
    from sqlmodel import Session

    from app.db.session import engine

    with (
        Session(engine) as session,
        httpx.Client(base_url=settings.BINANCE_BASE_URL, timeout=10) as client,
    ):
        written = _collect_all(session, client, datetime.now(UTC))
    log.info("market.collected", **written)
    return written


def _collect_all(session: "Session", client: httpx.Client, now: datetime) -> dict[str, int]:
    """Un passage : chaque symbole dans chaque timeframe. Un symbole en erreur vaut
    -1 ; une reponse de STOP_PASS_STATUS (IP bannie, pays refuse, limite
    d'appels persistante) arrete le passage : les symboles restants attendent le
    suivant."""
    from app.services.market import STOP_PASS_STATUS, active_symbols, collect_symbol

    written: dict[str, int] = {}
    for symbol in active_symbols(session):
        for timeframe in settings.market_timeframes:
            key = f"{symbol}:{timeframe}"
            try:
                written[key] = collect_symbol(
                    session, client, symbol, timeframe, now, settings.MARKET_BACKFILL_DAYS
                )
            except SoftTimeLimitExceeded:
                session.rollback()
                log.warning("market.collect_timeout", key=key)
                raise
            except Exception as exc:  # noqa: BLE001
                session.rollback()
                status = _http_status(exc)
                log.warning(
                    "market.collect_failed", key=key, error=type(exc).__name__, status=status
                )
                written[key] = -1
                if status in STOP_PASS_STATUS:
                    log.error("market.collect_stopped", key=key, status=status)
                    return written
    return written


def _http_status(exc: Exception) -> int | None:
    """Code HTTP de la reponse de Binance, ou None (reseau, base, autre)."""
    return exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None


@celery_app.task(name="sentinel.purge_expired")
def purge_expired() -> dict[str, int]:
    """Supprime les sessions et les liens de reinitialisation qui ne servent plus
    (app.services.accounts.purge_expired). Le journal d'actions est garde."""
    from sqlmodel import Session

    from app.db.session import engine
    from app.services import accounts

    with Session(engine) as session:
        deleted = accounts.purge_expired(session)
        session.commit()
    log.info("accounts.purged", **deleted)
    return deleted
