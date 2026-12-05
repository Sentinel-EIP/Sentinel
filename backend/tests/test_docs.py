"""Swagger (/docs) : utilisable de bout en bout en dev, coupe hors local."""

import os
import subprocess
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.api.routes import health
from app.core.config import Settings, get_settings
from app.main import docs_urls
from tests.conftest import PASSWORD, invite

SWAGGER = {"Origin": "http://localhost:8000"}  # page http://localhost:8000/docs
# Valeur de docker-compose.dev.yml : Vite et Swagger.
DEV_ORIGINS = "http://localhost:5173,http://localhost:8000"


def test_parcours_swagger_en_dev(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Depuis /docs : connexion (cookie pose), routes protegees, puis POST."""
    monkeypatch.setattr(get_settings(), "API_CORS_ORIGINS", DEV_ORIGINS)
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    token = invite(engine, "aurel@example.com")
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 201
    client.cookies.clear()  # deconnecte : on repart de la page /docs

    r = client.post(
        "/auth/login",
        json={"email": "aurel@example.com", "password": PASSWORD},
        headers=SWAGGER,
    )
    assert r.status_code == 200
    assert "sentinel_session=" in r.headers["set-cookie"]
    assert client.get("/users/me", headers=SWAGGER).json()["email"] == "aurel@example.com"
    assert client.post("/auth/logout", headers=SWAGGER).status_code == 204


def test_swagger_refuse_sans_l_origine_de_dev(client: TestClient, engine: Engine) -> None:
    """Sans docker-compose.dev.yml (API_CORS_ORIGINS vide), l'origine
    localhost:8000 n'est pas l'application : le controle CSRF la refuse."""
    r = client.post(
        "/auth/login", json={"email": "aurel@example.com", "password": PASSWORD}, headers=SWAGGER
    )
    assert r.status_code == 403


def test_docs_coupees_hors_local() -> None:
    prod = Settings(
        _env_file=None, ENVIRONMENT="production", APP_URL="https://sentinel.example.org"
    )  # type: ignore[call-arg]
    app = FastAPI(**docs_urls(prod))
    app.include_router(health.router)
    client = TestClient(app)
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(path).status_code == 404, path
    assert client.get("/health").status_code == 200


def test_app_reelle_sans_docs_en_production() -> None:
    """L'app de app.main elle-meme, chargee en production : /docs, /redoc et
    /openapi.json repondent 404. Sous-processus : app.main lit sa
    configuration a l'import, une seule fois."""
    code = (
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "client = TestClient(app)\n"
        "for path in ('/docs', '/redoc', '/openapi.json'):\n"
        "    assert client.get(path).status_code == 404, path\n"
        "assert client.get('/health').status_code == 200\n"
    )
    env = {**os.environ, "ENVIRONMENT": "production", "APP_URL": "https://sentinel.example.org"}
    subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=60)  # noqa: S603


def test_docs_servies_en_local() -> None:
    assert docs_urls(Settings(_env_file=None)) == {  # type: ignore[call-arg]
        "docs_url": "/docs",
        "redoc_url": "/redoc",
        "openapi_url": "/openapi.json",
    }
