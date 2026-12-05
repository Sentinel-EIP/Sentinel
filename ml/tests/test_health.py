from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health() -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_models_inventory() -> None:
    """N'annonce que les modules ecrits (pas sentiment ni regime, encore absents)."""
    body = client.get("/models").json()
    assert body == {"loaded": ["volatility_cone"], "available": ["volatility_cone"]}
