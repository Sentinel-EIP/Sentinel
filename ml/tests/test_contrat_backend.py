"""Contrat avec le backend : la vraie appli accepte sa requete et renvoie les
champs qu'il lit (contracts/ml/volatility_cone.json, lu aussi par le backend)."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.main import VolatilityConeRequest, VolatilityConeResponse, app

# Racine du depot en CI ; / dans le conteneur de dev, ou le dossier est monte.
CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "ml" / "volatility_cone.json"


def contract() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(CONTRACT.read_text())
    return data


def json_types(body: dict[str, Any]) -> dict[str, str]:
    """Nom et type JSON de chaque champ (un float a valeur entiere reste un float)."""
    return {key: type(value).__name__ for key, value in body.items()}


def test_requete_du_backend_acceptee() -> None:
    c = contract()
    # extra="forbid" : un champ renomme cote backend serait refuse ici.
    VolatilityConeRequest.model_validate(c["request"])
    r = TestClient(app).request(c["method"], c["path"], json=c["request"])
    assert r.status_code == 200, r.text


def test_reponse_conforme_a_l_exemple() -> None:
    """Memes champs, memes types JSON : le backend lit exactement ces cles."""
    c = contract()
    r = TestClient(app).request(c["method"], c["path"], json=c["request"])
    assert json_types(r.json()) == json_types(c["response"])
    VolatilityConeResponse.model_validate(c["response"])
