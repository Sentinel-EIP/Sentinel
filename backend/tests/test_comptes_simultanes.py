"""Deux demandes sur le meme compte au meme moment. Calculer l'empreinte d'un mot de passe
dure des dizaines de millisecondes : ce qu'une autre demande change pendant ce temps ne doit
etre ni ignore, ni efface."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.api.routes import auth, users
from app.models import AuditLog, User, UserSession
from app.services import accounts, email
from tests.conftest import PASSWORD, TEST_DATABASE_URL, invite, register

ALICE, NEW, OTHER = "alice@example.com", "le-nouveau-mot-de-passe", "un-autre-mot-de-passe"
Meanwhile = Callable[..., None]


@pytest.fixture
def meanwhile(monkeypatch: pytest.MonkeyPatch) -> Meanwhile:
    """`meanwhile(auth, "hash_password", action)` : `action` passe pendant ce calcul-la."""

    def during(module: object, name: str, action: Callable[[], None]) -> None:
        real = getattr(module, name)

        def slow(*args: str | None) -> object:
            result = real(*args)
            monkeypatch.setattr(module, name, real)
            action()
            return result

        monkeypatch.setattr(module, name, slow)

    return during


@pytest.fixture
def browser(client: TestClient, engine: Engine) -> Callable[[], TestClient]:
    """Un navigateur de plus, sans session. Alice a un compte."""
    register(client, engine, ALICE)
    return lambda: TestClient(client.app, raise_server_exceptions=False)


def reset_token(engine: Engine) -> str:
    with Session(engine) as s:
        user = s.exec(select(User).where(User.email == ALICE)).one()
        _, token = accounts.create_password_reset(s, user)
        s.commit()
    return token


def log_in(browser: TestClient, password: str) -> int:
    return browser.post("/auth/login", json={"email": ALICE, "password": password}).status_code


def reset(browser: TestClient, token: str, password: str = NEW) -> int:
    body = {"token": token, "password": password}
    return browser.post("/auth/password/reset", json=body).status_code


def set_active(engine: Engine, active: bool) -> None:
    with Session(engine) as s:
        user = s.exec(select(User).where(User.email == ALICE)).one()
        accounts.set_active(s, user, active)
        s.commit()


def test_reinitialiser_ferme_aussi_la_connexion_en_cours(
    client: TestClient, engine: Engine, browser: Callable[[], TestClient], meanwhile: Meanwhile
) -> None:
    thief, token = browser(), reset_token(engine)
    meanwhile(auth, "verify_password", lambda: _expect(reset(browser(), token), 204))
    assert log_in(thief, PASSWORD) == 401
    assert thief.get("/users/me").status_code == 401
    assert log_in(browser(), NEW) == 200


def test_une_connexion_ne_remet_pas_l_ancien_mot_de_passe(
    client: TestClient, engine: Engine, browser: Callable[[], TestClient], meanwhile: Meanwhile
) -> None:
    """Empreinte faite avec d'anciens reglages : la connexion la refait, donc elle ecrit."""
    with Session(engine) as s:
        user = s.exec(select(User).where(User.email == ALICE)).one()
        user.password_hash = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(
            PASSWORD
        )
        s.add(user)
        s.commit()
    token = reset_token(engine)
    meanwhile(auth, "hash_password", lambda: _expect(reset(browser(), token), 204))
    assert log_in(browser(), PASSWORD) == 401
    assert (log_in(browser(), PASSWORD), log_in(browser(), NEW)) == (401, 200)


def test_changer_le_mot_de_passe_n_annule_pas_une_reinitialisation(
    client: TestClient, engine: Engine, browser: Callable[[], TestClient], meanwhile: Meanwhile
) -> None:
    """`client` : quelqu'un qui a vole la session et l'ancien mot de passe."""
    token = reset_token(engine)
    meanwhile(users, "hash_password", lambda: _expect(reset(browser(), token), 204))
    body = {"current_password": PASSWORD, "new_password": OTHER}
    assert client.post("/users/me/password", json=body).status_code == 401
    assert client.get("/users/me").status_code == 401
    assert (log_in(browser(), OTHER), log_in(browser(), NEW)) == (401, 200)


def test_supprimer_son_compte_s_arrete_si_le_mot_de_passe_vient_de_changer(
    client: TestClient, engine: Engine, browser: Callable[[], TestClient], meanwhile: Meanwhile
) -> None:
    """`client` : quelqu'un qui a vole la session et l'ancien mot de passe."""
    token = reset_token(engine)
    meanwhile(users, "verify_password", lambda: _expect(reset(browser(), token), 204))
    assert client.post("/users/me/delete", json={"current_password": PASSWORD}).status_code == 401
    assert log_in(browser(), NEW) == 200


def test_devenu_admin_pendant_la_suppression_de_son_compte(
    client: TestClient, engine: Engine, browser: Callable[[], TestClient], meanwhile: Meanwhile
) -> None:
    def promote() -> None:
        with Session(engine) as s:
            s.exec(select(User).where(User.email == ALICE)).one().is_admin = True
            s.commit()

    meanwhile(users, "verify_password", promote)
    assert client.post("/users/me/delete", json={"current_password": PASSWORD}).status_code == 409
    assert log_in(browser(), PASSWORD) == 200


def test_un_lien_ouvert_deux_fois_en_meme_temps_ne_sert_qu_une_fois(
    client: TestClient, engine: Engine, browser: Callable[[], TestClient], meanwhile: Meanwhile
) -> None:
    token = reset_token(engine)
    meanwhile(auth, "hash_password", lambda: _expect(reset(browser(), token, NEW), 204))
    assert reset(browser(), token, OTHER) == 404
    assert (log_in(browser(), OTHER), log_in(browser(), NEW)) == (401, 200)


def test_un_compte_desactive_pendant_sa_connexion_n_a_pas_de_session(
    client: TestClient, engine: Engine, browser: Callable[[], TestClient], meanwhile: Meanwhile
) -> None:
    """Sinon elle resterait en base et marcherait de nouveau une fois le compte reactive."""
    alice = browser()
    meanwhile(auth, "verify_password", lambda: set_active(engine, False))
    assert log_in(alice, PASSWORD) == 401
    with Session(engine) as s:
        assert s.exec(select(UserSession)).all() == []
    set_active(engine, True)
    assert alice.get("/users/me").status_code == 401


def test_un_compte_supprime_pendant_sa_connexion(
    client: TestClient, engine: Engine, browser: Callable[[], TestClient], meanwhile: Meanwhile
) -> None:
    def delete() -> None:
        with Session(engine) as s:
            accounts.delete_user(s, s.exec(select(User).where(User.email == ALICE)).one())
            s.commit()

    meanwhile(auth, "verify_password", delete)
    assert log_in(browser(), PASSWORD) == 401
    with Session(engine) as s:
        [failed] = s.exec(select(AuditLog).where(AuditLog.action == "login_failed")).all()
        assert failed.user_id is None


def _expect(found: int, wanted: int) -> None:
    assert found == wanted


# ------------------------------------------------------------ de vraies demandes simultanees
needs_postgres = pytest.mark.skipif(not TEST_DATABASE_URL, reason="SQLite ignore les verrous")


def together(*calls: Callable[[], int]) -> list[int]:
    start = Barrier(len(calls))

    def run(call: Callable[[], int]) -> int:
        start.wait(timeout=10)
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


@needs_postgres
def test_dix_demandes_au_meme_instant_envoient_trois_liens(
    browser: Callable[[], TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []

    def record(to: str, url: str, minutes: int) -> bool:
        sent.append(url)
        return True

    monkeypatch.setattr(email, "send_password_reset", record)

    def ask() -> int:
        return browser().post("/auth/password/forgot", json={"email": ALICE}).status_code

    assert together(*[ask] * 10) == [202] * 10
    assert len(sent) == accounts.RESET_MAX_PER_HOUR


@needs_postgres
def test_revoquer_une_invitation_pendant_l_inscription(client: TestClient, engine: Engine) -> None:
    """Revoquee ou utilisee, jamais les deux : l'administrateur doit savoir si le compte existe."""
    register(client, engine, "admin@example.com", is_admin=True)
    for i in range(6):
        token = invite(engine, f"testeur{i}@example.com")
        newcomer = TestClient(client.app, raise_server_exceptions=False)
        number = client.get("/admin/invitations").json()[0]["id"]
        body = {"token": token, "password": PASSWORD}
        codes = together(
            lambda c=newcomer, b=body: c.post("/auth/register", json=b).status_code,  # type: ignore[misc]
            lambda n=number: client.delete(f"/admin/invitations/{n}").status_code,  # type: ignore[misc]
        )
        assert codes in ([201, 409], [404, 204])


@needs_postgres
def test_deux_actions_d_administration_sur_le_meme_compte(
    client: TestClient, engine: Engine
) -> None:
    register(client, engine, "admin@example.com", is_admin=True)
    for i in range(6):
        register(
            TestClient(client.app, raise_server_exceptions=False), engine, f"testeur{i}@example.com"
        )
        target = client.get("/admin/users").json()[-1]["id"]
        path = f"/admin/users/{target}"
        codes = together(
            lambda p=path: client.delete(p).status_code,  # type: ignore[misc]
            lambda p=path: client.delete(p).status_code,  # type: ignore[misc]
            lambda p=path: client.post(f"{p}/deactivate").status_code,  # type: ignore[misc]
            lambda p=path: client.post(f"{p}/password-reset").status_code,  # type: ignore[misc]
        )
        assert sorted(codes[:2]) == [204, 404]
        assert set(codes[2:]) <= {200, 204, 404}


@needs_postgres
def test_supprimer_son_compte_deux_fois_en_meme_temps(
    client: TestClient, engine: Engine, browser: Callable[[], TestClient]
) -> None:
    """Double clic, ou deux onglets : une seule suppression, et jamais d'erreur 500."""
    tabs = [browser(), browser()]
    assert [log_in(tab, PASSWORD) for tab in tabs] == [200, 200]
    body = {"current_password": PASSWORD}
    codes = together(
        lambda: tabs[0].post("/users/me/delete", json=body).status_code,
        lambda: tabs[1].post("/users/me/delete", json=body).status_code,
    )
    assert sorted(codes) == [204, 401]
    with Session(engine) as s:
        assert s.exec(select(User)).all() == []
        deleted = select(AuditLog).where(AuditLog.action == "account_deleted")
        assert len(s.exec(deleted).all()) == 1
