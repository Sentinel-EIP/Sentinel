"""Configuration gunicorn de l'image prod (backend/gunicorn.conf.py)."""

import importlib
import runpy
from pathlib import Path

import pytest

CONF = Path(__file__).resolve().parents[1] / "gunicorn.conf.py"


@pytest.fixture(autouse=True)
def _multiproc(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Le fichier pose PROMETHEUS_MULTIPROC_DIR s'il manque : on le fixe ici pour
    # ne pas changer l'environnement des autres tests.
    monkeypatch.setenv("PROMETHEUS_MULTIPROC_DIR", str(tmp_path))


def test_workers_par_defaut_a_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WEB_CONCURRENCY", raising=False)
    assert runpy.run_path(str(CONF))["workers"] == 2


def test_workers_lus_dans_web_concurrency(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEB_CONCURRENCY", "3")
    assert runpy.run_path(str(CONF))["workers"] == 3


def test_classe_de_worker_importable() -> None:
    # Regle : gunicorn doit pouvoir charger la classe configuree, sinon l'API de
    # prod ne demarre pas. Elle vient du paquet uvicorn-worker, pas de
    # uvicorn.workers (deprecie, retire dans une prochaine version d'uvicorn).
    module, _, classe = runpy.run_path(str(CONF))["worker_class"].rpartition(".")
    assert module == "uvicorn_worker"
    assert hasattr(importlib.import_module(module), classe)
