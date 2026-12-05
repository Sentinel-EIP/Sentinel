import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.errors import ErrorOut
from app.main import app

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "dev"}


def test_health_renvoie_le_commit_deploye(monkeypatch: pytest.MonkeyPatch) -> None:
    """GIT_SHA (argument de build de l'image) relie un retour de testeur au code."""
    monkeypatch.setattr(get_settings(), "GIT_SHA", "3f9fed9476db")
    assert client.get("/health").json()["version"] == "3f9fed9476db"


def test_openapi_is_valid() -> None:
    """Test contract minimal : le schema OpenAPI se genere sans erreur."""
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert "paths" in response.json()


def test_openapi_decrit_le_vrai_format_d_erreur() -> None:
    """Chaque route documente ErrorOut ; jamais le HTTPValidationError de FastAPI,
    que l'API ne renvoie pas."""
    schema = client.get("/openapi.json").json()
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            ref = operation["responses"]["default"]["content"]["application/json"]["schema"]
            assert ref == {"$ref": "#/components/schemas/ErrorOut"}, (method, path)
            assert "422" not in operation["responses"], (method, path)
    assert "HTTPValidationError" not in schema["components"]["schemas"]


def test_une_vraie_erreur_respecte_errorout() -> None:
    r = client.post("/auth/login", json={"email": "pas-un-email"})
    assert r.status_code == 422
    assert ErrorOut.model_validate(r.json()).error.details
