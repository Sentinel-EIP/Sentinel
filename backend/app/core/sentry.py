"""Remontee des erreurs vers Sentry (ou GlitchTip, compatible), si SENTRY_DSN
est defini. Sans DSN, rien n'est active ni envoye.

Appele au demarrage de l'api, du worker Celery et du service feed : le SDK
active seul ses integrations FastAPI, Celery, SQLAlchemy, Redis et httpx.
Les erreurs sont rattachees a l'environnement et au commit deploye (GIT_SHA).

Aucune donnee personnelle : ni identite, ni cookie, ni corps de requete, ni
parametres d'URL (?email=...), ni variables locales des traces, ni parametres
SQL (data_collection, qui remplace send_default_pii depuis sentry-sdk 3). Seuls User-Agent et X-Request-ID sont
gardes parmi les en-tetes, pour relier l'erreur aux journaux.
"""

from typing import TYPE_CHECKING

import sentry_sdk

from app.core.config import get_settings

if TYPE_CHECKING:
    from sentry_sdk._types import DataCollectionUserOptions

DATA_COLLECTION: "DataCollectionUserOptions" = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "allowlist", "terms": ["user-agent", "x-request-id"]}},
    "url_query_params": {"mode": "off"},
    "http_bodies": [],
    "stack_frame_variables": False,
    "database_query_data": False,
}


def init_sentry() -> bool:
    """Active Sentry si SENTRY_DSN est defini ; renvoie True s'il l'est."""
    settings = get_settings()
    if not settings.SENTRY_DSN:
        return False
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.ENVIRONMENT,
        release=settings.GIT_SHA,
        data_collection=DATA_COLLECTION,
    )
    return True
