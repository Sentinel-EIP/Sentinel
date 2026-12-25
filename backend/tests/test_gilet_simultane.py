"""Deux clics au meme moment ne depassent pas une limite : chaque ecriture du gilet
attend la precedente (app.services.portfolio.lock_user).

PostgreSQL seulement : SQLite ignore les verrous de ligne."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import sleep
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine

from app.risk.check import CheckResult, check_order
from app.services import gilet
from tests.conftest import TEST_DATABASE_URL
from tests.gilet_outils import SAFE, seed

pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL absent")

POSITIONS, CLICKS = "/portfolio/positions", 6


def together(call: Callable[[int], Response]) -> list[int]:
    """Lance CLICKS requetes en meme temps et rend leurs statuts, tries."""
    start = Barrier(CLICKS)

    def click(i: int) -> int:
        start.wait(timeout=10)
        return call(i).status_code

    with ThreadPoolExecutor(CLICKS) as pool:
        return sorted(pool.map(click, range(CLICKS)))


def test_une_seule_place_un_seul_trade(
    trader: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow_check(*args: Any) -> CheckResult:
        # Laisse aux autres clics le temps de compter les trades avant l'ecriture : sans
        # le verrou, plusieurs passeraient a chaque fois, pas de temps en temps.
        sleep(0.1)
        return check_order(*args)

    monkeypatch.setattr(gilet, "check_order", slow_check)
    for _ in range(7):
        seed(engine, exit_price=1_000)
    # 7 trades sur 8 : un seul des clics passe.
    assert together(lambda _: trader.post(POSITIONS, json=SAFE)) == [201] + [409] * (CLICKS - 1)
    assert len(trader.get(POSITIONS, params={"status": "open"}).json()) == 1


def test_une_position_ne_se_ferme_qu_une_fois(trader: TestClient, engine: Engine) -> None:
    pid = seed(engine)
    statuses = together(lambda _: trader.post(f"{POSITIONS}/{pid}/close"))
    assert statuses == [200] + [409] * (CLICKS - 1)


def test_ouvrir_et_changer_de_capital_en_meme_temps(trader: TestClient) -> None:
    # Jamais une position ouverte sous un capital, puis jugee avec un autre.
    def call(i: int) -> Response:
        if i % 2:
            return trader.post(POSITIONS, json=SAFE)
        return trader.put("/portfolio/account", json={"capital": 9_000})

    statuses = together(call)
    assert set(statuses) <= {200, 201, 409}
    capital = trader.get("/portfolio/account").json()["capital"]
    changed = 200 in statuses
    assert capital == (9_000 if changed else 10_000)


def test_regler_la_meme_limite_en_meme_temps(trader: TestClient) -> None:
    # La premiere ecriture cree la ligne : les autres la modifient, sans erreur 500.
    path = "/risk/rules/max_daily_trades"
    assert (
        together(lambda i: trader.put(path, json={"value": 7 - i, "mode": "block"}))
        == [200] * CLICKS
    )
    [rule] = [r for r in trader.get("/risk/rules").json() if r["kind"] == "max_daily_trades"]
    assert rule["value"] == 2  # la plus stricte demandee
