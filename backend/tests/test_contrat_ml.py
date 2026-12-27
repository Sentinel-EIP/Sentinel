"""Contrat avec le service ML : le backend envoie la requete de l'exemple et lit
sa reponse (contracts/ml/volatility_cone.json, verifie aussi par ml/tests)."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.services import ml_client
from tests.test_analysis import fake_ml, seed_candles

# Racine du depot en CI ; / dans le conteneur de dev, ou le dossier est monte.
CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "ml" / "volatility_cone.json"


@pytest.fixture
def contract() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(CONTRACT.read_text())
    return data


def test_requete_envoyee_conforme(
    contract: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Meme methode, meme chemin, meme corps JSON que l'exemple."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=contract["response"])

    fake_ml(monkeypatch, handler)
    sent = contract["request"]
    ml_client.volatility_cone(
        sent["symbol"],
        sent["closes"],
        sent["horizon_hours"],
        sent["interval_hours"],
        sent["confidence"],
    )
    (request,) = requests
    assert (request.method, request.url.path) == (contract["method"], contract["path"])
    assert json.loads(request.content) == sent


def test_reponse_du_ml_lue_par_la_route(
    contract: dict[str, Any],
    client: TestClient,
    engine: Engine,
    logged_in_as_alice: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La route stocke et renvoie l'analyse a partir de la vraie reponse du ML."""
    seed_candles(engine, 60)
    response = contract["response"]
    fake_ml(monkeypatch, lambda _: httpx.Response(200, json=response))
    r = client.post(
        "/analysis/volatility",
        json={"symbol": "BTCEUR", "timeframe": "1h", "horizon_hours": 4},
        headers=logged_in_as_alice,
    )
    assert r.status_code == 201, r.text
    out = r.json()
    for key in ("model_version", "confidence", "reliability", "explanation"):
        assert out[key] == response[key]
    for key in ("reference_price", "lower", "upper", "volatility", "note"):
        assert out["value"][key] == response[key]
