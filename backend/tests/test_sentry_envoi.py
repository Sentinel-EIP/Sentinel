"""Sentry de bout en bout : ce que le SDK envoie vraiment, sans compte ni reseau.

test_sentry.py verifie les options passees a sentry_sdk.init ; ici, le vrai SDK
tourne avec ces options et un transport local qui garde les envois. Une montee
de version de sentry-sdk qui changerait le sens d'une option (et laisserait
partir un cookie ou un e-mail) casse ce test.
"""

from collections.abc import Generator
from typing import Any
from urllib.parse import quote

import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport

from app.api.routes import health
from app.core import sentry
from app.core.config import get_settings

# Construits a l'execution : le contexte de source envoye avec la pile (les
# lignes autour de l'erreur) ne doit pas contenir ces valeurs par hasard.
COOKIE_VALUE = "-".join(["jeton", "de", "session", "secret"])
EMAIL = "@".join(["alice", "example.com"])


class LocalTransport(Transport):
    """Garde les envois en memoire au lieu de les poster a Sentry."""

    def __init__(self, options: dict[str, Any]) -> None:
        super().__init__(options)
        self.envelopes: list[Envelope] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        self.envelopes.append(envelope)

    def events(self) -> list[dict[str, Any]]:
        return [
            item.payload.json
            for envelope in self.envelopes
            for item in envelope.items
            if item.headers.get("type") == "event" and item.payload.json
        ]


@pytest.fixture
def transport(monkeypatch: pytest.MonkeyPatch) -> Generator[LocalTransport, None, None]:
    """Sentry actif via init_sentry (vraies options), envois gardes en local."""
    monkeypatch.setattr(get_settings(), "SENTRY_DSN", "https://cle@sentry.invalid/1")
    monkeypatch.setattr(get_settings(), "GIT_SHA", "sha-de-test")
    real_init = sentry_sdk.init
    local: list[LocalTransport] = []

    def init_with_local_transport(**options: Any) -> None:
        local.append(LocalTransport(options))
        real_init(transport=local[0], **options)

    monkeypatch.setattr(sentry_sdk, "init", init_with_local_transport)
    assert sentry.init_sentry() is True
    yield local[0]
    # Retour a l'etat des autres tests : plus aucun client Sentry actif.
    sentry_sdk.get_client().close()
    sentry_sdk.get_global_scope().set_client(None)


def test_erreur_api_envoyee_sans_donnee_personnelle(
    transport: LocalTransport, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> None:
        raise RuntimeError("erreur de test sentry api")

    monkeypatch.setattr(health, "get_settings", broken)
    r = client.get(
        f"/health?email={EMAIL}",
        headers={
            "Cookie": f"sentinel_session={COOKIE_VALUE}",
            "User-Agent": "navigateur-de-test",
            "X-Request-ID": "requete-123",
        },
    )
    assert r.status_code == 500
    sentry_sdk.flush(5)

    (event,) = transport.events()
    assert event["exception"]["values"][-1]["value"] == "erreur de test sentry api"
    assert (event["release"], event["environment"]) == ("sha-de-test", "local")
    request = event["request"]
    # Seuls User-Agent et X-Request-ID gardent leur valeur (liste blanche).
    assert request["headers"]["user-agent"] == "navigateur-de-test"
    assert request["headers"]["x-request-id"] == "requete-123"
    assert not request.get("cookies")
    assert not request.get("query_string")
    assert not event.get("user")
    text = repr(event)
    assert COOKIE_VALUE not in text
    assert EMAIL not in text
    assert quote(EMAIL) not in text


def test_erreur_celery_envoyee(transport: LocalTransport) -> None:
    from app.worker import celery_app

    @celery_app.task(name="test.sentry_boom")
    def boom() -> None:
        raise ValueError("erreur de test sentry celery")

    try:
        boom.apply()
    finally:
        celery_app.tasks.pop("test.sentry_boom", None)
    sentry_sdk.flush(5)

    (event,) = transport.events()
    assert event["exception"]["values"][-1]["value"] == "erreur de test sentry celery"
    assert (event["release"], event["environment"]) == ("sha-de-test", "local")


def test_plus_rien_apres_le_test() -> None:
    """Les tests ci-dessus ne laissent aucun client actif aux suivants."""
    assert not sentry_sdk.get_client().is_active()
