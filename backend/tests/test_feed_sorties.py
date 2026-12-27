"""Service feed : la surveillance des stops tourne a cote des prix (app/feed/position_watch.py)."""

import asyncio
import os
import signal
from typing import Any

import fakeredis
import pytest

from app.feed import position_watch, runner


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(position_watch, "CHECK_EVERY", 0.01)
    monkeypatch.setattr(position_watch, "RETRY_AFTER", 0.01)


async def test_la_surveillance_reprend_apres_un_echec() -> None:
    calls, again = 0, asyncio.Event()

    async def check() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError("base injoignable")
        if calls == 3:
            again.set()

    task = asyncio.create_task(position_watch.run_every_second(check))
    await asyncio.wait_for(again.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_le_service_surveille_pendant_que_les_prix_tournent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checked = asyncio.Event()
    loop = asyncio.get_running_loop()

    async def fake_run(*_: Any) -> None:
        await asyncio.sleep(3600)

    monkeypatch.setattr(runner.Redis, "from_url", lambda _url: fakeredis.FakeAsyncRedis())
    monkeypatch.setattr(runner, "run", fake_run)
    monkeypatch.setattr(
        runner, "run_auto_close", lambda _prices: loop.call_soon_threadsafe(checked.set)
    )
    task = asyncio.create_task(runner.serve())
    await asyncio.wait_for(checked.wait(), 2)
    os.kill(os.getpid(), signal.SIGTERM)  # docker stop
    await asyncio.wait_for(task, 2)  # la surveillance s'arrete avec le reste


async def test_un_echec_des_limites_ne_ralentit_pas_les_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le service lance aussi la surveillance des pertes. En echec, elle attend avant de
    reessayer ; les stops, eux, continuent chaque seconde."""
    failed, checked = asyncio.Event(), asyncio.Event()
    loop, passes = asyncio.get_running_loop(), 0
    monkeypatch.setattr(position_watch, "RETRY_AFTER", 3600)

    async def fake_run(*_: Any) -> None:
        await asyncio.sleep(3600)

    def close(_: Any) -> None:
        nonlocal passes
        passes += failed.is_set()
        if passes == 3:
            loop.call_soon_threadsafe(checked.set)

    def note(_: Any) -> None:
        loop.call_soon_threadsafe(failed.set)
        raise ConnectionError("base injoignable")

    monkeypatch.setattr(runner.Redis, "from_url", lambda _url: fakeredis.FakeAsyncRedis())
    monkeypatch.setattr(runner, "run", fake_run)
    monkeypatch.setattr(runner, "run_auto_close", close)
    monkeypatch.setattr(runner, "run_loss_watch", note)
    task = asyncio.create_task(runner.serve())
    await asyncio.wait_for(checked.wait(), 2)
    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(task, 2)
