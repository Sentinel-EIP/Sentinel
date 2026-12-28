"""Un service ML lent ou qui repond n'importe quoi ne casse ni l'analyse, ni les autres routes."""

import json
from collections.abc import Callable
from functools import partial
from threading import BoundedSemaphore, Event
from typing import Any

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, delete

from app.main import app
from app.models import User
from app.services import ml_client
from tests.test_analysis import BODY, fake_ml, ml_cone, seed_candles


@pytest.fixture
def analyse(
    client: TestClient, engine: Engine, logged_in_as_alice: dict[str, str]
) -> Callable[[], httpx.Response]:
    seed_candles(engine, 100)
    return lambda: client.post("/analysis/volatility", json=BODY, headers=logged_in_as_alice)


def cone_with(**changes: Any) -> Callable[[httpx.Request], httpx.Response]:
    """La bonne reponse du ML, avec des valeurs remplacees ; "" retire le champ."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = ml_cone(request).json() | changes
        # json.dumps ecrit Infinity et NaN, que httpx refuserait.
        return httpx.Response(200, content=json.dumps({k: v for k, v in body.items() if v != ""}))

    return handler


@pytest.mark.parametrize(
    "changes",
    [
        {"model_version": ""},  # champ absent
        {"lower": ""},
        {"lower": None},
        {"lower": "abc"},
        {"upper": float("inf")},
        {"volatility": float("nan")},
        {"confidence": None},
        {"explanation": None},
        {"model_version": "v" * 33},  # trop long pour la base
    ],
    ids=str,
)
def test_une_reponse_incomplete_n_est_ni_une_500_ni_enregistree(
    client: TestClient,
    analyse: Callable[[], httpx.Response],
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, Any],
) -> None:
    fake_ml(monkeypatch, cone_with(**changes))
    r = analyse()
    assert (r.status_code, r.json()["error"]["code"]) == (503, "service_unavailable")
    assert client.get("/analysis/results").json() == []


def test_un_refus_du_ml_a_le_format_des_requetes_invalides(
    analyse: Callable[[], httpx.Response], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_ml(monkeypatch, lambda _: httpx.Response(422, json={"detail": "prix invalides"}))
    error = analyse().json()["error"]
    assert (error["code"], error["message"]) == ("validation_error", "prix invalides")
    assert error["details"][0]["message"] == "prix invalides"


def test_compte_supprime_pendant_l_analyse(
    engine: Engine, analyse: Callable[[], httpx.Response], monkeypatch: pytest.MonkeyPatch
) -> None:
    def cone(request: httpx.Request) -> httpx.Response:
        with Session(engine) as s:
            s.exec(delete(User))
            s.commit()
        return ml_cone(request)

    fake_ml(monkeypatch, cone)
    assert analyse().status_code == 401


def test_trop_d_analyses_a_la_fois_sont_refusees_tout_de_suite(
    analyse: Callable[[], httpx.Response], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chacune occupe un fil d'execution : sans limite, un ML lent bloque toutes les routes."""
    free_calls = BoundedSemaphore(1)
    monkeypatch.setattr(ml_client, "_free_calls", free_calls)
    down = [False, True, False]  # une reussite, une panne, une reussite
    seen = fake_ml(monkeypatch, lambda r: httpx.Response(500) if down.pop(0) else ml_cone(r))
    with free_calls:  # une autre analyse est en cours
        assert analyse().status_code == 503
    assert seen == []
    # La place est rendue, apres une reussite comme apres une panne.
    assert [analyse().status_code for _ in range(3)] == [201, 503, 201]


async def test_la_sonde_de_docker_repond_sans_fil_libre() -> None:
    limiter = anyio.to_thread.current_default_thread_limiter()
    release, total = Event(), limiter.total_tokens
    limiter.total_tokens = 1
    try:
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(partial(anyio.to_thread.run_sync, lambda: release.wait(10)))
            await anyio.wait_all_tasks_blocked()
            transport = httpx.ASGITransport(app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
                with anyio.move_on_after(2) as waited:
                    assert (await api.get("/health")).status_code == 200
                release.set()
            assert not waited.cancelled_caught
    finally:
        release.set()
        limiter.total_tokens = total
