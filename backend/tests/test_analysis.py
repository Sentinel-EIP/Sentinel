"""Analyses : appel du service ML, stockage, erreurs, historique."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.event import listen
from sqlmodel import Session

from app.models import Candle
from app.services import ml_client
from app.services.market import upsert_candles
from tests.conftest import register

HOUR = timedelta(hours=1)


def last_closed_hour() -> datetime:
    """Ouverture de la derniere bougie 1h cloturee."""
    return datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - HOUR


def seed_candles(engine: Engine, n: int, end: datetime | None = None) -> None:
    """n bougies 1h, la derniere ouverte a `end` (par defaut : a jour)."""
    start = (end or last_closed_hour()) - HOUR * (n - 1)
    with Session(engine) as s:
        upsert_candles(
            s,
            [
                Candle(
                    symbol="BTCEUR",
                    timeframe="1h",
                    ts=start + HOUR * i,
                    open=100,
                    high=101,
                    low=99,
                    close=100 + (i % 5),
                    volume=1,
                )
                for i in range(n)
            ],
        )


def ml_cone(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    last = body["closes"][-1]
    return httpx.Response(
        200,
        json={
            "symbol": body["symbol"],
            "horizon_hours": body["horizon_hours"],
            "effective_horizon_hours": float(body["horizon_hours"]),
            "confidence": body["confidence"],
            "reference_price": last,
            "lower": last * 0.97,
            "upper": last * 1.03,
            "volatility": 0.01,
            "reliability": 0.79,
            "backtest_size": 400,
            "sample_size": len(body["closes"]) - 1,
            "model_version": "realized-vol-v1",
            "explanation": "explication",
            "note": "Amplitude probable. Aucune direction implicite.",
        },
    )


def fake_ml(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> list[dict[str, Any]]:
    """Remplace le service ML ; renvoie la liste des corps de requete recus."""
    seen: list[dict[str, Any]] = []
    real = httpx.Client

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return handler(request)

    def factory(**kwargs: Any) -> httpx.Client:
        return real(transport=httpx.MockTransport(recording), **kwargs)

    monkeypatch.setattr(ml_client.httpx, "Client", factory)
    return seen


BODY = {"symbol": "BTCEUR", "timeframe": "1h", "horizon_hours": 4, "confidence": 0.8}


def test_analyse_stockee_et_journalisee(
    client: TestClient,
    engine: Engine,
    logged_in_as_alice: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    end = last_closed_hour()
    seed_candles(engine, 600, end)
    seen = fake_ml(monkeypatch, ml_cone)
    r = client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice)
    assert r.status_code == 201, r.text
    result = r.json()
    assert result["kind"] == "volatility_cone"
    assert result["reliability"] == 0.79
    assert result["value"]["upper"] > result["value"]["lower"]
    assert result["value"]["as_of"] == end.isoformat()
    # 500 dernieres bougies, pas de 1 h, dans l'ordre.
    assert len(seen[0]["closes"]) == 500
    assert seen[0]["interval_hours"] == 1

    history = client.get("/analysis/results?symbol=BTCEUR", headers=logged_in_as_alice).json()
    assert [h["id"] for h in history] == [result["id"]]
    assert client.get("/analysis/results?kind=autre", headers=logged_in_as_alice).json() == []
    activity = client.get("/users/me/activity", headers=logged_in_as_alice).json()
    assert activity[0]["action"] == "volatility_analysis"


def test_resultats_limites_a_l_utilisateur_connecte(
    client: TestClient,
    engine: Engine,
    logged_in_as_alice: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_candles(engine, 600)
    fake_ml(monkeypatch, ml_cone)
    mine = client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice).json()

    bob = TestClient(client.app)  # autre navigateur, autre cookie de session
    register(bob, engine, "bob@example.com")

    # Bob ne voit pas l'analyse d'alice, alice la voit.
    assert bob.get("/analysis/results").json() == []
    alice_ids = [
        h["id"] for h in client.get("/analysis/results", headers=logged_in_as_alice).json()
    ]
    assert alice_ids == [mine["id"]]


def test_historique_insuffisant(
    client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]
) -> None:
    seed_candles(engine, 10)
    r = client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice)
    assert r.status_code == 409
    assert "10 bougies" in r.json()["error"]["message"]


def test_donnees_perimees(
    client: TestClient,
    engine: Engine,
    logged_in_as_alice: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Collecte arretee depuis 2 jours : pas de cone « pour les 4 prochaines
    heures » calcule sur un vieux prix, ni enregistre."""
    seed_candles(engine, 100, last_closed_hour() - timedelta(days=2))
    seen = fake_ml(monkeypatch, ml_cone)
    r = client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice)
    assert r.status_code == 409
    assert "Donnees perimees" in r.json()["error"]["message"]
    assert seen == []
    assert client.get("/analysis/results", headers=logged_in_as_alice).json() == []


def test_connexion_rendue_pendant_l_appel_ml(
    client: TestClient,
    engine: Engine,
    logged_in_as_alice: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La connexion a la base retourne au pool avant l'appel ML (jusqu'a 10 s)."""
    seed_candles(engine, 100)
    events: list[str] = []
    listen(engine, "checkin", lambda *_: events.append("connexion rendue"))
    listen(engine, "checkout", lambda *_: events.append("connexion prise"))

    def cone(request: httpx.Request) -> httpx.Response:
        events.append("appel ml")
        return ml_cone(request)

    fake_ml(monkeypatch, cone)
    r = client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice)
    assert r.status_code == 201, r.text
    before_ml = events[: events.index("appel ml")]
    assert before_ml[-1] == "connexion rendue"


def test_symbole_jamais_collecte(client: TestClient, logged_in_as_alice: dict[str, str]) -> None:
    r = client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    ("handler", "code"),
    [
        (lambda _: httpx.Response(500, json={}), 503),
        (lambda _: httpx.Response(422, json={"detail": "prix invalides"}), 422),
    ],
)
def test_erreurs_du_service_ml(
    client: TestClient,
    engine: Engine,
    logged_in_as_alice: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
    code: int,
) -> None:
    seed_candles(engine, 100)
    fake_ml(monkeypatch, handler)
    r = client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice)
    assert r.status_code == code


@pytest.mark.parametrize(
    ("ml_status", "ml_body", "code", "message"),
    [
        # Route absente ou mal configuree cote ML : pas la faute de l'utilisateur.
        (404, b'{"detail": "Not Found"}', 503, "Service d'analyse indisponible"),
        (401, b"", 503, "Service d'analyse indisponible"),
        # Reponse 200 illisible : 503, jamais une 500.
        (200, b"<html>proxy</html>", 503, "Service d'analyse indisponible"),
        (200, b"[1, 2]", 503, "Service d'analyse indisponible"),
        # Refus sans texte lisible : message generique, sans detail interne.
        (400, b"oops", 422, ml_client.REJECTED_MESSAGE),
        (
            422,
            b'{"detail": [{"loc": ["body", "closes"], "msg": "x"}]}',
            422,
            ml_client.REJECTED_MESSAGE,
        ),
    ],
    ids=["404", "401", "200-non-json", "200-pas-un-objet", "400-non-json", "422-validation"],
)
def test_reponses_inattendues_du_service_ml(
    client: TestClient,
    engine: Engine,
    logged_in_as_alice: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    ml_status: int,
    ml_body: bytes,
    code: int,
    message: str,
) -> None:
    # Regle : seul un refus explicite du ML (400, 422) devient une 422 pour
    # l'utilisateur ; toute autre reponse inattendue est une indisponibilite
    # (503), jamais une 500, et ne montre aucun detail interne du service ML.
    seed_candles(engine, 100)
    fake_ml(monkeypatch, lambda _: httpx.Response(ml_status, content=ml_body))
    r = client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice)
    assert r.status_code == code
    assert r.json()["error"]["message"] == message


def test_service_ml_injoignable(
    client: TestClient,
    engine: Engine,
    logged_in_as_alice: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_candles(engine, 100)

    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refuse")

    fake_ml(monkeypatch, down)
    r = client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice)
    assert r.status_code == 503
    assert r.json()["error"]["message"] == "Service d'analyse indisponible"


def test_authentification_requise(client: TestClient) -> None:
    assert client.post("/analysis/volatility", json=BODY).status_code == 401
    assert client.get("/analysis/results").status_code == 401
