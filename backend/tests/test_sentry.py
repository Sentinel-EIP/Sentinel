"""Sentry : active seulement si SENTRY_DSN est defini, sans donnee personnelle."""

from typing import Any

import pytest
import sentry_sdk

from app.core import sentry
from app.core.config import get_settings


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kwargs: seen.append(kwargs))
    return seen


def test_rien_sans_dsn(calls: list[dict[str, Any]]) -> None:
    assert get_settings().SENTRY_DSN == ""
    assert sentry.init_sentry() is False
    assert calls == []


def test_active_avec_dsn(calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = "https://cle@o1.ingest.de.sentry.io/1"
    monkeypatch.setattr(get_settings(), "SENTRY_DSN", dsn)
    monkeypatch.setattr(get_settings(), "GIT_SHA", "3f9fed9")
    assert sentry.init_sentry() is True
    (options,) = calls
    assert (options["dsn"], options["release"], options["environment"]) == (dsn, "3f9fed9", "local")
    collected = options["data_collection"]
    assert collected["user_info"] is False
    assert collected["http_bodies"] == []
    assert collected["cookies"] == {"mode": "off"}
    assert collected["url_query_params"] == {"mode": "off"}
    assert collected["stack_frame_variables"] is False


def test_options_acceptees_par_le_sdk() -> None:
    """Les options sont valides pour la version installee (sentry-sdk 3 a
    remplace send_default_pii) : un client se cree sans erreur, sans envoi."""
    client = sentry_sdk.Client(dsn=None, data_collection=sentry.DATA_COLLECTION)
    assert client.options["data_collection"]["user_info"] is False
