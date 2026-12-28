"""Inscription sur invitation, sessions par cookie, mot de passe oublie."""

from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import pytest
from argon2 import PasswordHasher
from celery.schedules import crontab
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlmodel import Session, col, select

from app import cli
from app.api.deps import SESSION_COOKIE
from app.core import security
from app.core.config import Settings, get_settings
from app.models import AuditLog, Invitation, PasswordReset, User, UserSession
from app.models.base import as_utc
from app.services import accounts, email
from tests.conftest import PASSWORD, invite, register

ALICE = "alice@example.com"


def login(client: TestClient, email_: str = ALICE, password: str = PASSWORD) -> Any:
    return client.post("/auth/login", json={"email": email_, "password": password})


def actions(engine: Engine) -> list[str]:
    with Session(engine) as s:
        return [a.action for a in s.exec(select(AuditLog).order_by(col(AuditLog.id)))]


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
    assert "httponly" in cookie
    assert "samesite=lax" in cookie

    # Usage unique. Formulaire renvoye apres l'inscription (double clic lent,
    # nouvel essai apres une erreur reseau) : 409, le compte existe.
    again = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert again.status_code == 409
    assert again.json()["error"]["message"] == "Un compte existe deja pour cet email"
    with Session(engine) as s:
        assert len(s.exec(select(User)).all()) == 1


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


def test_invitation_utilisee_compte_supprime(client: TestClient, engine: Engine) -> None:
    token = invite(engine, ALICE)
    client.post("/auth/register", json={"token": token, "password": PASSWORD})
    with Session(engine) as s:
        s.delete(s.exec(select(User)).one())
        s.commit()
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 404
    assert r.json()["error"]["message"] == "Invitation invalide ou expiree"


def test_compte_deja_existant(client: TestClient, engine: Engine) -> None:
    register(client, engine, ALICE)
    token = invite(engine, ALICE)
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 409


def test_double_envoi_de_l_inscription(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Deux requetes simultanees passent toutes deux la verification : la seconde
    # bute sur l'unicite de l'email au flush. Simule en sautant la verification.
    register(client, engine, ALICE)
    token = invite(engine, ALICE)
    monkeypatch.setattr(accounts, "find_user", lambda *_: None)
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 409
    assert r.json()["error"]["message"] == "Un compte existe deja pour cet email"
    with Session(engine) as s:
        assert len(s.exec(select(User)).all()) == 1
        assert [i.used_at is None for i in s.exec(select(Invitation))] == [False, True]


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
    assert token not in stored
    assert session_token not in stored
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


def sessions_de(engine: Engine) -> list[int]:
    """L'id du compte de chaque session ouverte en base."""
    with Session(engine) as s:
        return sorted(us.user_id for us in s.exec(select(UserSession)))


def test_connexion_ferme_la_session_du_cookie_deja_present(
    client: TestClient, engine: Engine
) -> None:
    # Regle : un navigateur n'a qu'une session. Se connecter (meme compte ou
    # autre compte) ferme en base celle de son cookie, qui sinon resterait
    # valide jusqu'a expiration sans que personne ne la voie.
    register(client, engine, ALICE)
    alice = client.get("/users/me").json()["id"]
    assert login(client).status_code == 200
    assert sessions_de(engine) == [alice]

    bob_client = TestClient(client.app)
    register(bob_client, engine, "bob@example.com")
    bob = bob_client.get("/users/me").json()["id"]
    assert login(client, "bob@example.com").status_code == 200
    assert client.get("/users/me").json()["id"] == bob
    # Plus aucune session d'alice ; celle de bob sur son propre client reste.
    assert sessions_de(engine) == [bob, bob]


def test_connexion_refusee_garde_la_session_en_cours(client: TestClient, engine: Engine) -> None:
    register(client, engine, ALICE)
    assert login(client, password="mauvais-mot-de-passe").status_code == 401
    assert client.get("/users/me").status_code == 200


def test_inscription_ferme_la_session_du_cookie_deja_present(
    client: TestClient, engine: Engine
) -> None:
    register(client, engine, ALICE)
    register(client, engine, "bob@example.com")
    bob = client.get("/users/me").json()
    assert bob["email"] == "bob@example.com"
    assert sessions_de(engine) == [bob["id"]]


@pytest.mark.parametrize("email_", [ALICE, "inconnu@example.com"])
def test_connexion_refusee_meme_message(client: TestClient, engine: Engine, email_: str) -> None:
    register(client, engine, ALICE)
    r = login(client, email_, "mauvais-mot-de-passe")
    assert r.status_code == 401
    assert r.json()["error"]["message"] == "Identifiants invalides"
    assert "login_failed" in actions(engine)


@pytest.mark.parametrize(
    ("email_", "password"), [(ALICE, "court"), ("a@b", PASSWORD), ("alice", "x")]
)
def test_connexion_hors_regles_d_inscription(
    client: TestClient, engine: Engine, email_: str, password: str
) -> None:
    # Seules les longueurs maximales sont verifiees : 401, pas 422.
    register(client, engine, ALICE)
    r = login(client, email_, password)
    assert r.status_code == 401
    assert r.json()["error"]["message"] == "Identifiants invalides"


def test_connexion_trop_longue(client: TestClient) -> None:
    assert login(client, password="x" * 129).status_code == 422
    assert login(client, "a" * 250 + "@example.com").status_code == 422
    assert login(client, "", PASSWORD).status_code == 422


def test_hash_ancien_profil_accepte_puis_refait(client: TestClient, engine: Engine) -> None:
    # Hash fait avec les reglages par defaut d'argon2-cffi (64 Mio, 4 fils),
    # ceux d'avant le profil OWASP : toujours valide, refait a la connexion.
    register(client, engine, ALICE)
    with Session(engine) as s:
        user = s.exec(select(User)).one()
        user.password_hash = PasswordHasher().hash(PASSWORD)
        s.add(user)
        s.commit()
    assert security.needs_rehash(PasswordHasher().hash(PASSWORD))
    assert login(client).status_code == 200
    with Session(engine) as s:
        new_hash = s.exec(select(User)).one().password_hash
    assert "m=19456,t=2,p=1" in new_hash
    assert not security.needs_rehash(new_hash)
    assert login(client).status_code == 200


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
        expires = as_utc(s.exec(select(UserSession)).one().expires_at)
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
        expires = as_utc(s.exec(select(UserSession)).one().expires_at)
    assert expires <= now + timedelta(hours=1, minutes=1)


@pytest.mark.parametrize(
    ("app_url", "secure"),
    [("https://sentinel.example.org", True), ("http://localhost:8080", False)],
)
def test_cookie_secure_si_app_url_en_https(
    client: TestClient,
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    app_url: str,
    secure: bool,
) -> None:
    """L'option Secure suit APP_URL, quel que soit ENVIRONMENT (souvent oublie)."""
    monkeypatch.setattr(get_settings(), "APP_URL", app_url)
    token = invite(engine, ALICE)
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert ("secure" in r.headers["set-cookie"].lower()) is secure


def test_nom_du_cookie() -> None:
    # Prefixe __Host- des que l'application est en https : un sous-domaine
    # voisin ne peut pas poser ce cookie. En http (local, smoke test de la CI),
    # nom simple, que le smoke test lit.
    https = "https://sentinel.example.org"
    prod = Settings(ENVIRONMENT="production", APP_URL=https)
    assert prod.session_cookie == "__Host-sentinel_session"
    assert Settings(ENVIRONMENT="local", APP_URL=https).session_cookie == "__Host-sentinel_session"
    assert Settings(ENVIRONMENT="local").session_cookie == "sentinel_session"
    assert get_settings().session_cookie == SESSION_COOKIE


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


def test_mot_de_passe_oublie_limite_par_compte(
    client: TestClient, engine: Engine, mails: list[tuple[str, str, str]]
) -> None:
    register(client, engine, ALICE)
    responses = [
        client.post("/auth/password/forgot", json={"email": ALICE})
        for _ in range(accounts.RESET_MAX_PER_HOUR + 2)
    ]
    # Meme reponse, mais pas plus de RESET_MAX_PER_HOUR emails dans l'heure.
    assert {r.status_code for r in responses} == {202}
    assert len({r.text for r in responses}) == 1
    assert len(mails) == accounts.RESET_MAX_PER_HOUR

    # Une heure plus tard, un nouveau lien part.
    with Session(engine) as s:
        for reset in s.exec(select(PasswordReset)):
            reset.created_at = datetime.now(UTC) - timedelta(hours=1, minutes=1)
            s.add(reset)
        s.commit()
    client.post("/auth/password/forgot", json={"email": ALICE})
    assert len(mails) == accounts.RESET_MAX_PER_HOUR + 1


def test_reinitialisation_invalide_les_autres_liens(
    client: TestClient, engine: Engine, mails: list[tuple[str, str, str]]
) -> None:
    register(client, engine, ALICE)
    client.post("/auth/password/forgot", json={"email": ALICE})
    client.post("/auth/password/forgot", json={"email": ALICE})
    old, new = (reset_token(m[2]) for m in mails)
    body = {"token": new, "password": "nouveau-mot-de-passe"}
    assert client.post("/auth/password/reset", json=body).status_code == 204
    # L'ancien lien, reste dans la boite mail, ne sert plus.
    body = {"token": old, "password": "encore-un-autre"}
    assert client.post("/auth/password/reset", json=body).status_code == 404


def test_lien_dans_le_fragment(client: TestClient, engine: Engine) -> None:
    # Le jeton suit un #, jamais envoye au serveur : absent des journaux HTTP.
    assert accounts.link("inscription", "abc") == f"{get_settings().APP_URL}/inscription#abc"


# ---------------------------------------------------------------- changement
def test_changer_de_mot_de_passe(
    client: TestClient, engine: Engine, mails: list[tuple[str, str, str]]
) -> None:
    register(client, engine, ALICE)
    other = TestClient(client.app)  # poste partage, reste connecte
    assert login(other).status_code == 200
    client.post("/auth/password/forgot", json={"email": ALICE})
    pending = reset_token(mails[0][2])
    url = "/users/me/password"

    wrong = client.post(url, json={"current_password": "pas-le-bon", "new_password": "x" * 12})
    assert wrong.status_code == 400
    assert wrong.json()["error"]["message"] == "Mot de passe actuel incorrect"
    short = client.post(url, json={"current_password": PASSWORD, "new_password": "court"})
    assert short.status_code == 422
    assert other.get("/users/me").status_code == 200

    r = client.post(
        url, json={"current_password": PASSWORD, "new_password": "nouveau-mot-de-passe"}
    )
    assert r.status_code == 204
    # Ce navigateur reste connecte (avec une nouvelle session), les autres non.
    assert client.get("/users/me").status_code == 200
    assert other.get("/users/me").status_code == 401
    assert login(other).status_code == 401
    assert login(other, password="nouveau-mot-de-passe").status_code == 200
    # Un lien de reinitialisation en attente ne sert plus.
    body = {"token": pending, "password": "encore-un-autre"}
    assert client.post("/auth/password/reset", json=body).status_code == 404
    assert {"password_change_failed", "password_changed"} <= set(actions(engine))


def test_changer_de_mot_de_passe_renouvelle_la_session(client: TestClient, engine: Engine) -> None:
    # Un attaquant a copie le cookie de la victime. La victime change son mot de
    # passe depuis ce navigateur : la copie ne doit plus rien ouvrir, et la
    # victime reste connectee avec un nouveau cookie.
    register(client, engine, ALICE)
    copie = TestClient(client.app)
    copie.cookies.set(SESSION_COOKIE, client.cookies[SESSION_COOKIE])
    assert copie.get("/users/me").status_code == 200

    body = {"current_password": PASSWORD, "new_password": "nouveau-mot-de-passe"}
    r = client.post("/users/me/password", json=body)
    assert r.status_code == 204
    assert copie.get("/users/me").status_code == 401
    assert client.get("/users/me").status_code == 200
    assert client.cookies[SESSION_COOKIE] != copie.cookies[SESSION_COOKIE]
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
    assert f"max-age={get_settings().SESSION_MAX_DAYS * 86400}" in cookie
    with Session(engine) as s:
        assert len(s.exec(select(UserSession)).all()) == 1


def test_changer_de_mot_de_passe_sans_session(client: TestClient) -> None:
    body = {"current_password": PASSWORD, "new_password": "nouveau-mot-de-passe"}
    assert client.post("/users/me/password", json=body).status_code == 401


# ---------------------------------------------------------------- emails
def test_email_non_configure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "SMTP_HOST", "")
    assert email.send("a@example.com", "sujet", "corps") is False


class FakeSMTP:
    sent: ClassVar[list[Any]] = []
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
    assert email.send_invitation("a@example.com", "https://x/inscription#t", 7) is True
    assert FakeSMTP.sent[-1]["To"] == "a@example.com"
    assert "https://x/inscription#t" in FakeSMTP.sent[-1].get_content()

    monkeypatch.setattr(FakeSMTP, "fail", True)
    assert email.send_password_reset("a@example.com", "https://x", 60) is False


# ---------------------------------------------------------------- commande en ligne
def test_cli_inviter(engine: Engine, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    monkeypatch.setattr(cli, "engine", engine)
    cli.main(["inviter", "Chef@Example.com", "--admin"])
    out = capsys.readouterr().out
    assert "Invitation admin pour chef@example.com" in out
    with Session(engine) as s:
        invitation = s.exec(select(Invitation)).one()
    assert invitation.is_admin
    assert invitation.created_by is None
    token = out.strip().splitlines()[-1].split("#")[1]
    assert security.token_hash(token) == invitation.token_hash


def test_cli_compte_existant(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    register(client, engine, ALICE)
    monkeypatch.setattr(cli, "engine", engine)
    with pytest.raises(SystemExit, match="existe deja"):
        cli.main(["inviter", ALICE])


@pytest.mark.parametrize(
    "address", ["", "alice", f"{ALICE}, bob@example.com", f"Alice <{ALICE}>", "a" * 300 + "@x.fr"]
)
def test_cli_adresse_mal_ecrite(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    """Deux adresses dans la meme invitation : le meme lien partirait aux deux personnes."""
    monkeypatch.setattr(cli, "engine", engine)
    with pytest.raises(SystemExit, match="invalide"):
        cli.main(["inviter", address])
    with Session(engine) as s:
        assert s.exec(select(Invitation)).all() == []


def test_cli_desactiver_et_reactiver(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    register(client, engine, ALICE)
    monkeypatch.setattr(cli, "engine", engine)
    cli.main(["desactiver", "Alice@Example.com"])
    assert "Compte alice@example.com desactive" in capsys.readouterr().out
    assert client.get("/users/me").status_code == 401
    assert login(client).status_code == 401
    with Session(engine) as s:
        assert s.exec(select(UserSession)).all() == []

    cli.main(["reactiver", ALICE])
    assert "reactive" in capsys.readouterr().out
    assert login(client).status_code == 200
    with Session(engine) as s:
        logs = s.exec(select(AuditLog).where(AuditLog.action.startswith("user_"))).all()  # type: ignore[attr-defined]
    assert [(a.action, a.user_id, a.detail["cli"]) for a in logs] == [
        ("user_deactivated", None, True),
        ("user_reactivated", None, True),
    ]
    with pytest.raises(SystemExit, match="Aucun compte"):
        cli.main(["desactiver", "inconnu@example.com"])


def test_cli_role_admin_puis_testeur(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    # Regle : le role se donne et se retire par la CLI, et vaut tout de suite,
    # sans que le compte ait a se reconnecter.
    register(client, engine, ALICE)
    monkeypatch.setattr(cli, "engine", engine)
    assert client.get("/admin/users").status_code == 403

    cli.main(["role", "Alice@Example.com", "admin"])
    assert "Compte alice@example.com : admin" in capsys.readouterr().out
    assert client.get("/admin/users").status_code == 200

    cli.main(["role", ALICE, "testeur"])
    assert "testeur" in capsys.readouterr().out
    assert client.get("/admin/users").status_code == 403
    with Session(engine) as s:
        logs = s.exec(select(AuditLog).where(AuditLog.action == "user_role_changed")).all()
    assert [(a.user_id, a.detail["is_admin"], a.detail["cli"]) for a in logs] == [
        (None, True, True),
        (None, False, True),
    ]
    with pytest.raises(SystemExit, match="Aucun compte"):
        cli.main(["role", "inconnu@example.com", "admin"])
    with pytest.raises(SystemExit):
        cli.main(["role", ALICE, "superadmin"])  # role inconnu : refuse par argparse


# ---------------------------------------------------------------- purge
def test_purge_des_sessions_et_liens_expires(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import worker
    from app.db import session as db_session

    register(client, engine, ALICE)  # une session valide
    now = datetime.now(UTC)
    with Session(engine) as s:
        user_id = s.exec(select(User)).one().id
        assert user_id is not None
        s.add(UserSession(token_hash="a" * 64, user_id=user_id, expires_at=now - timedelta(1)))
        for name, expires, used in [
            ("expire", now - timedelta(minutes=1), None),
            ("perime", now - timedelta(minutes=1), now - timedelta(minutes=30)),
            ("utilise", now + timedelta(minutes=30), now),
            ("valide", now + timedelta(minutes=30), None),
        ]:
            s.add(
                PasswordReset(
                    token_hash=name.ljust(64, "0"),
                    user_id=user_id,
                    expires_at=expires,
                    used_at=used,
                )
            )
        s.add(AuditLog(user_id=user_id, action="login", created_at=now - timedelta(days=400)))
        s.commit()

    monkeypatch.setattr(db_session, "engine", engine)
    assert worker.purge_expired.run() == {"sessions": 1, "password_resets": 2}
    with Session(engine) as s:
        assert len(s.exec(select(UserSession)).all()) == 1
        # Un lien utilise reste jusqu'a son expiration : il compte dans la
        # limite du mot de passe oublie (RESET_MAX_PER_HOUR).
        remaining = sorted(r.token_hash.rstrip("0") for r in s.exec(select(PasswordReset)))
        assert remaining == ["utilise", "valide"]
        # Journal d'actions jamais purge (duree a fixer par l'equipe).
        assert len(s.exec(select(AuditLog)).all()) == 2
    assert client.get("/users/me").status_code == 200


def test_purge_planifiee_chaque_jour() -> None:
    from app import worker

    schedule = worker.celery_app.conf.beat_schedule["purge-expired"]
    assert schedule["task"] == "sentinel.purge_expired"
    assert schedule["schedule"] == crontab(hour=3, minute=0)


# ---------------------------------------------------------------- securite
def test_cle_trop_courte_refusee(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "API_SECRET_KEY", SecretStr("court"))
    with pytest.raises(RuntimeError, match="32 caracteres"):
        security.check_secret_key()


def test_hash_et_verification() -> None:
    h = security.hash_password("mot-de-passe-solide")
    assert security.verify_password("mot-de-passe-solide", h)
    assert not security.verify_password("autre", h)
    assert not security.verify_password("compte-inexistant", None)
    assert not security.verify_password("x", "pas-un-hash")
    assert not security.needs_rehash(h)
    assert not security.needs_rehash("pas-un-hash")
