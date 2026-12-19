"""Client du service ML (couche 2). Seul point de contact backend -> ML."""

from typing import Any

import httpx

from app.core.config import get_settings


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
) -> dict[str, Any]:
    payload = {
        "symbol": symbol,
        "closes": closes,
        "horizon_hours": horizon_hours,
        "interval_hours": interval_hours,
        "confidence": confidence,
    }
    try:
        with httpx.Client(base_url=get_settings().ML_SERVICE_URL, timeout=10) as client:
            response = client.post("/volatility/cone", json=payload)
    except httpx.HTTPError as exc:
        raise MLUnavailableError(type(exc).__name__) from exc
    if response.status_code in REJECTED_STATUS:
        body = _json(response)
        detail = body.get("detail") if isinstance(body, dict) else None
        raise MLRejectedError(detail if isinstance(detail, str) else REJECTED_MESSAGE)
    if response.status_code != 200:
        raise MLUnavailableError(f"http {response.status_code}")
    result = _json(response)
    if not isinstance(result, dict):
        raise MLUnavailableError("reponse illisible")
    return result
