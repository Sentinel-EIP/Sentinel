"""Client du service ML (couche 2). Seul point de contact backend -> ML."""

from threading import BoundedSemaphore
from typing import Any

import httpx
from pydantic import BaseModel, Field, FiniteFloat, ValidationError

from app.core.config import get_settings

# Appels simultanes au plus, par processus de l'API. Chacun occupe un fil d'execution (jusqu'a
# 10 s si le ML est lent), et les autres routes partagent les memes 40 fils.
MAX_CALLS = 8
_free_calls = BoundedSemaphore(MAX_CALLS)


class MLUnavailableError(Exception):
    """Le service ML ne repond pas, ou repond en erreur serveur."""


class MLRejectedError(Exception):
    """Le service ML refuse la requete (donnees insuffisantes ou invalides)."""


# Seuls 400 et 422 veulent dire « donnees refusees ». Tout autre code (404 d'une
# route deplacee, 401, 405...) est une panne de configuration, pas la faute de
# l'utilisateur : service indisponible.
REJECTED_STATUS = {400, 422}
# Message montre a l'utilisateur quand le refus n'a pas de texte lisible (corps
# non JSON, ou liste d'erreurs de validation de FastAPI : details internes).
REJECTED_MESSAGE = "Donnees refusees par le service d'analyse"


class VolatilityCone(BaseModel):
    """La reponse du service ML (contracts/ml/volatility_cone.json). Une valeur absente, infinie
    ou d'un autre type est une panne : elle ne doit ni planter la route, ni etre enregistree."""

    reference_price: FiniteFloat
    lower: FiniteFloat
    upper: FiniteFloat
    volatility: FiniteFloat
    horizon_hours: int
    effective_horizon_hours: FiniteFloat
    confidence: FiniteFloat
    reliability: FiniteFloat | None  # None : historique trop court pour la mesurer
    backtest_size: int
    sample_size: int
    model_version: str = Field(max_length=32)  # taille de la colonne en base
    explanation: str
    note: str


def _json(response: httpx.Response) -> Any:
    """Corps JSON, ou None s'il n'est pas du JSON."""
    try:
        return response.json()
    except ValueError:
        return None


def volatility_cone(
    symbol: str,
    closes: list[float],
    horizon_hours: int,
    interval_hours: float,
    confidence: float,
) -> VolatilityCone:
    payload = {
        "symbol": symbol,
        "closes": closes,
        "horizon_hours": horizon_hours,
        "interval_hours": interval_hours,
        "confidence": confidence,
    }
    if not _free_calls.acquire(blocking=False):
        raise MLUnavailableError("trop d'analyses en cours")
    try:
        with httpx.Client(base_url=get_settings().ML_SERVICE_URL, timeout=10) as client:
            response = client.post("/volatility/cone", json=payload)
    except httpx.HTTPError as exc:
        raise MLUnavailableError(type(exc).__name__) from exc
    finally:
        _free_calls.release()
    if response.status_code in REJECTED_STATUS:
        body = _json(response)
        detail = body.get("detail") if isinstance(body, dict) else None
        raise MLRejectedError(detail if isinstance(detail, str) else REJECTED_MESSAGE)
    if response.status_code != 200:
        raise MLUnavailableError(f"http {response.status_code}")
    try:
        return VolatilityCone.model_validate(_json(response))
    except ValidationError as exc:
        raise MLUnavailableError("reponse illisible") from exc
