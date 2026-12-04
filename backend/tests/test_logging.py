"""Journaux JSON (structlog et bibliotheque standard) et identifiant de requete."""

import json
import logging

import pytest
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import install_error_handlers
from app.core.logging import (
    REQUEST_ID_HEADER,
    configure_logging,
    log,
    request_id,
    request_id_middleware,
)

configure_logging()
demo = FastAPI()
install_error_handlers(demo)
demo.middleware("http")(request_id_middleware)


@demo.get("/ok")
def ok() -> dict[str, str]:
    log.info("demo.ok")
    return {"status": "ok"}


@demo.get("/boom")
def boom() -> None:
    raise RuntimeError("panne")


client = TestClient(demo, raise_server_exceptions=False)


def lines(caplog: pytest.LogCaptureFixture) -> list[dict[str, object]]:
    """Lignes telles que les ecrit le handler de la racine (sortie standard)."""
    (handler,) = [
        h
        for h in logging.getLogger().handlers
        if isinstance(h.formatter, structlog.stdlib.ProcessorFormatter)
    ]
    assert handler.formatter is not None
    return [json.loads(handler.formatter.format(record)) for record in caplog.records]


def test_identifiant_genere_et_renvoye(caplog: pytest.LogCaptureFixture) -> None:
    r = client.get("/ok")
    rid = r.headers[REQUEST_ID_HEADER]
    assert len(rid) == 32
    assert client.get("/ok").headers[REQUEST_ID_HEADER] != rid  # un par requete
    events = [e for e in lines(caplog) if e["event"] == "demo.ok"]
    assert events[0]["request_id"] == rid


def test_identifiant_du_proxy_repris() -> None:
    r = client.get("/ok", headers={REQUEST_ID_HEADER: "a1b2c3d4e5f6"})
    assert r.headers[REQUEST_ID_HEADER] == "a1b2c3d4e5f6"


@pytest.mark.parametrize("value", ["", "x" * 129, 'abc"} {"admin', "a b"])
def test_identifiant_douteux_remplace(value: str) -> None:
    assert request_id(value) != value
    assert len(request_id(value)) == 32


def test_erreur_500_avec_identifiant(caplog: pytest.LogCaptureFixture) -> None:
    """Le testeur cite l'identifiant de la 500 ; la ligne de journal porte le meme."""
    r = client.get("/boom", headers={REQUEST_ID_HEADER: "rid-de-la-panne"})
    assert r.status_code == 500
    assert r.headers[REQUEST_ID_HEADER] == "rid-de-la-panne"
    events = [e for e in lines(caplog) if e["event"] == "api.unexpected_error"]
    assert events[0]["request_id"] == "rid-de-la-panne"
    assert events[0]["level"] == "error"
    assert "RuntimeError: panne" in str(events[0]["exception"])


def test_bibliotheque_standard_en_json(caplog: pytest.LogCaptureFixture) -> None:
    """uvicorn, Celery, SQLAlchemy... : meme format JSON que structlog."""
    logging.getLogger("uvicorn.error").warning("message de %s", "uvicorn")
    event = lines(caplog)[-1]
    assert event["event"] == "message de uvicorn"
    assert event["logger"] == "uvicorn.error"
    assert event["level"] == "warning"
    assert "timestamp" in event


def test_identifiant_lisible_par_le_front_de_dev() -> None:
    """Vite (localhost:5173) est une autre origine que l'API : sans
    expose_headers, le navigateur cacherait X-Request-ID au front."""
    from fastapi.middleware.cors import CORSMiddleware

    from app.main import app

    (cors,) = [m for m in app.user_middleware if m.cls is CORSMiddleware]
    assert cors.kwargs["expose_headers"] == [REQUEST_ID_HEADER]


def test_celery_garde_le_format_json() -> None:
    """Un recepteur de setup_logging empeche Celery d'imposer son format texte."""
    from celery.signals import setup_logging

    from app import worker

    assert setup_logging.receivers
    worker.keep_json_logging()
    (handler,) = logging.getLogger().handlers
    assert isinstance(handler.formatter, structlog.stdlib.ProcessorFormatter)
