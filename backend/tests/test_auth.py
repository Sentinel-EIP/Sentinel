"""Inscription sur invitation, sessions par cookie, mot de passe oublie."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app import cli
from app.api.deps import SESSION_COOKIE
from app.core import security
from app.core.config import get_settings
from app.models import AuditLog, Invitation, PasswordReset, User, UserSession
from app.services import accounts, email
from tests.conftest import PASSWORD, invite, register

ALICE = "alice@example.com"


def login(client: TestClient, email_: str = ALICE, password: str = PASSWORD) -> Any:
    return client.post("/auth/login", json={"email": email_, "password": password})


def actions(engine: Engine) -> list[str]:
    with Session(engine) as s:
        return [a.action for a in s.exec(select(AuditLog).order_by(AuditLog.id))]


# ---------------------------------------------------------------- inscription
def test_inscription_par_invitation(client: TestClient, engine: Engine) -> None:
    token = invite(engine, "  Alice@Example.COM ")
    info = client.post("/auth/invitation", json={"token": token})
    assert info.status_code == 200
    assert info.json()["email"] == ALICE

    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 201
    assert (r.json()["email"], r.json()["is_admin"]) == (ALICE, False)
    assert "password_hash" not in r.text
    # Connecte d'office : le cookie de session est pose.
    assert client.get("/users/me").json()["email"] == ALICE
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie

    # Usage unique.
    again = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert again.status_code == 404


def test_invitation_admin(client: TestClient, engine: Engine) -> None:
    register(client, engine, "chef@example.com", is_admin=True)
    assert client.get("/users/me").json()["is_admin"] is True


@pytest.mark.parametrize("etat", ["inconnue", "expiree", "revoquee"])
def test_invitation_inutilisable(client: TestClient, engine: Engine, etat: str) -> None:
    token = invite(engine, ALICE)
    with Session(engine) as s:
        invitation = s.exec(select(Invitation)).one()
        if etat == "expiree":
            invitation.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        if etat == "revoquee":
            invitation.revoked_at = datetime.now(UTC)
        s.add(invitation)
        s.commit()
    if etat == "inconnue":
        token = security.new_token()
    for path, body in [
        ("/auth/invitation", {"token": token}),
        ("/auth/register", {"token": token, "password": PASSWORD}),
    ]:
        r = client.post(path, json=body)
        assert r.status_code == 404
        assert r.json()["error"]["message"] == "Invitation invalide ou expiree"


def test_compte_deja_existant(client: TestClient, engine: Engine) -> None:
    register(client, engine, ALICE)
    token = invite(engine, ALICE)
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 409


def test_mot_de_passe_trop_court(client: TestClient, engine: Engine) -> None:
    token = invite(engine, ALICE)
    assert (
        client.post("/auth/register", json={"token": token, "password": "court"}).status_code == 422
    )


def test_jetons_jamais_stockes_en_clair(client: TestClient, engine: Engine) -> None:
    token = invite(engine, ALICE)
    client.post("/auth/register", json={"token": token, "password": PASSWORD})
    session_token = client.cookies[SESSION_COOKIE]
    with Session(engine) as s:
        stored = [i.token_hash for i in s.exec(select(Invitation))]
        stored += [u.token_hash for u in s.exec(select(UserSession))]
    assert token not in stored and session_token not in stored
    assert security.token_hash(token) in stored


# ---------------------------------------------------------------- connexion
def test_connexion_et_deconnexion(client: TestClient, engine: Engine) -> None:
    register(client, engine, ALICE)
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/users/me").status_code == 401

    r = login(client, "ALICE@example.com")
    assert r.status_code == 200
    assert client.get("/users/me").status_code == 200

    assert client.post("/auth/logout").status_code == 204
    assert SESSION_COOKIE not in client.cookies
    with Session(engine) as s:
        assert s.exec(select(UserSession)).all() == []
    assert actions(engine) == ["register", "login"]


@pytest.mark.parametrize("email_", [ALICE, "inconnu@example.com"])
def test_connexion_refusee_meme_message(client: TestClient, engine: Engine, email_: str) -> None:
    register(client, engine, ALICE)
    r = login(client, email_, "mauvais-mot-de-passe")
    assert r.status_code == 401
    assert r.json()["error"]["message"] == "Identifiants invalides"
    assert "login_failed" in actions(engine)


def test_compte_desactive(client: TestClient, engine: Engine) -> None:
    register(client, engine, ALICE)
    with Session(engine) as s:
        user = s.exec(select(User)).one()
        user.is_active = False
        s.add(user)
        s.commit()
    assert client.get("/users/me").status_code == 401
    assert login(client).status_code == 401


@pytest.mark.parametrize("cookie", [None, "pas-une-session"])
def test_route_protegee(client: TestClient, cookie: str | None) -> None:
    if cookie:
        client.cookies.set(SESSION_COOKIE, cookie)
    r = client.get("/users/me")
    assert r.status_code == 401
    assert r.json()["error"]["message"] == "Authentification requise"


def test_session_expiree(client: TestClient, engine: Engine) -> None:
    register(client, engine, ALICE)
    with Session(engine) as s:
        user_session = s.exec(select(UserSession)).one()
        user_session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        s.add(user_session)
        s.commit()
    assert client.get("/users/me").status_code == 401
    with Session(engine) as s:
        assert s.exec(select(UserSession)).all() == []


def test_session_glissante_et_plafonnee(client: TestClient, engine: Engine) -> None:
    register(client, engine, ALICE)
    settings = get_settings()
    now = datetime.now(UTC)
    # Active il y a 2 h : prolongee de SESSION_IDLE_DAYS.
    with Session(engine) as s:
        user_session = s.exec(select(UserSession)).one()
        user_session.last_seen_at = now - timedelta(hours=2)
        user_session.expires_at = now + timedelta(hours=1)
        s.add(user_session)
        s.commit()
    assert client.get("/users/me").status_code == 200
    with Session(engine) as s:
        expires = accounts._utc(s.exec(select(UserSession)).one().expires_at)
    assert expires > now + timedelta(days=settings.SESSION_IDLE_DAYS - 1)

    # Ouverte il y a presque SESSION_MAX_DAYS : jamais au-dela du plafond.
    with Session(engine) as s:
        user_session = s.exec(select(UserSession)).one()
        user_session.created_at = now - timedelta(days=settings.SESSION_MAX_DAYS, hours=-1)
        user_session.last_seen_at = now - timedelta(hours=2)
        s.add(user_session)
        s.commit()
    assert client.get("/users/me").status_code == 200
    with Session(engine) as s:
        expires = accounts._utc(s.exec(select(UserSession)).one().expires_at)
    assert expires <= now + timedelta(hours=1, minutes=1)


def test_cookie_secure_hors_local(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "ENVIRONMENT", "production")
    token = invite(engine, ALICE)
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert "secure" in r.headers["set-cookie"].lower()


# ---------------------------------------------------------------- origine (CSRF)
def test_origine_etrangere_refusee(client: TestClient, engine: Engine) -> None:
    register(client, engine, ALICE)
    evil = {"Origin": "https://site-malveillant.example"}
    r = client.post("/auth/logout", headers=evil)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden"
    # Lecture : jamais bloquee. Origine de l'application : acceptee.
    assert client.get("/users/me", headers=evil).status_code == 200
    app_origin = {"Origin": get_settings().APP_URL}
    assert client.post("/auth/logout", headers=app_origin).status_code == 204


# ---------------------------------------------------------------- mot de passe oublie
@pytest.fixture
def mails(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    sent: list[tuple[str, str, str]] = []

    def fake_send(to: str, subject: str, body: str) -> bool:
        sent.append((to, subject, body))
        return True

    monkeypatch.setattr(email, "send", fake_send)
    return sent


def reset_token(body: str) -> str:
    return body.split("/mot-de-passe#")[1].split()[0]


def test_mot_de_passe_oublie(
    client: TestClient, engine: Engine, mails: list[tuple[str, str, str]]
) -> None:
    register(client, engine, ALICE)
    other = TestClient(client.app)  # autre appareil, encore connecte
    assert login(other).status_code == 200

    inconnu = client.post("/auth/password/forgot", json={"email": "inconnu@example.com"})
    connu = client.post("/auth/password/forgot", json={"email": ALICE})
    # Meme reponse : on ne revele pas quels emails ont un compte.
    assert inconnu.status_code == connu.status_code == 202
    assert inconnu.json() == connu.json()
    assert [m[0] for m in mails] == [ALICE]

    token = reset_token(mails[0][2])
    r = client.post(
        "/auth/password/reset", json={"token": token, "password": "nouveau-mot-de-passe"}
    )
    assert r.status_code == 204
    # Toutes les sessions sont fermees, l'ancien mot de passe ne marche plus.
    assert other.get("/users/me").status_code == 401
    assert login(client).status_code == 401
    assert login(client, password="nouveau-mot-de-passe").status_code == 200
    # Usage unique.
    again = client.post(
        "/auth/password/reset", json={"token": token, "password": "encore-un-autre"}
    )
    assert again.status_code == 404
    assert {"password_reset_requested", "password_reset"} <= set(actions(engine))


def test_lien_de_reinitialisation_expire(
    client: TestClient, engine: Engine, mails: list[tuple[str, str, str]]
) -> None:
    register(client, engine, ALICE)
    client.post("/auth/password/forgot", json={"email": ALICE})
    with Session(engine) as s:
        reset = s.exec(select(PasswordReset)).one()
        reset.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        s.add(reset)
        s.commit()
    token = reset_token(mails[0][2])
    r = client.post(
        "/auth/password/reset", json={"token": token, "password": "nouveau-mot-de-passe"}
    )
    assert r.status_code == 404


def test_lien_dans_le_fragment(client: TestClient, engine: Engine) -> None:
    # Le jeton suit un #, jamais envoye au serveur : absent des journaux HTTP.
    assert accounts.link("inscription", "abc") == f"{get_settings().APP_URL}/inscription#abc"


# ---------------------------------------------------------------- emails
def test_email_non_configure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "SMTP_HOST", "")
    assert email.send("a@example.com", "sujet", "corps") is False


class FakeSMTP:
    sent: list[Any] = []
    fail = False

    def __init__(self, host: str, port: int, timeout: int) -> None:
        if FakeSMTP.fail:
            raise OSError("injoignable")

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def starttls(self, context: object) -> None:
        pass

    def login(self, user: str, password: str) -> None:
        pass

    def send_message(self, message: Any) -> None:
        FakeSMTP.sent.append(message)


def test_email_par_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "SMTP_USER", "compte")
    monkeypatch.setattr(email.smtplib, "SMTP", FakeSMTP)
    assert email.invitation("a@example.com", "https://x/inscription#t", 7) is True
    assert FakeSMTP.sent[-1]["To"] == "a@example.com"
    assert "https://x/inscription#t" in FakeSMTP.sent[-1].get_content()

    monkeypatch.setattr(FakeSMTP, "fail", True)
    assert email.password_reset("a@example.com", "https://x", 60) is False


# ---------------------------------------------------------------- commande en ligne
def test_cli_inviter(engine: Engine, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    monkeypatch.setattr(cli, "engine", engine)
    cli.main(["inviter", "Chef@Example.com", "--admin"])
    out = capsys.readouterr().out
    assert "Invitation admin pour chef@example.com" in out
    with Session(engine) as s:
        invitation = s.exec(select(Invitation)).one()
    assert invitation.is_admin and invitation.created_by is None
    token = out.strip().splitlines()[-1].split("#")[1]
    assert security.token_hash(token) == invitation.token_hash


def test_cli_compte_existant(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    register(client, engine, ALICE)
    monkeypatch.setattr(cli, "engine", engine)
    with pytest.raises(SystemExit, match="existe deja"):
        cli.main(["inviter", ALICE])


# ---------------------------------------------------------------- securite
def test_cle_trop_courte_refusee(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "API_SECRET_KEY", "court")
    with pytest.raises(RuntimeError, match="32 caracteres"):
        security.check_secret_key()


def test_hash_et_verification() -> None:
    h = security.hash_password("mot-de-passe-solide")
    assert security.verify_password("mot-de-passe-solide", h)
    assert not security.verify_password("autre", h)
    assert not security.verify_password("compte-inexistant", None)
    assert not security.verify_password("x", "pas-un-hash")
