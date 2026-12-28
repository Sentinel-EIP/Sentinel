"""Administration de la beta : invitations, comptes (desactivation, suppression,
suivi des testeurs), lien de reinitialisation."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, col, select

from app.models import AuditLog, Invitation, PasswordReset, UserSession
from tests.conftest import PASSWORD, register


def test_reserve_aux_admins(client: TestClient, engine: Engine) -> None:
    assert client.get("/admin/invitations").status_code == 401
    register(client, engine, "alice@example.com")
    r = client.get("/admin/invitations")
    assert r.status_code == 403
    assert r.json()["error"]["message"] == "Reserve aux administrateurs"
    assert client.post("/admin/invitations", json={"email": "x@example.com"}).status_code == 403


def test_inviter_et_s_inscrire(client: TestClient, logged_in_as_admin: dict[str, str]) -> None:
    r = client.post(
        "/admin/invitations", json={"email": "Bob@Example.com"}, headers=logged_in_as_admin
    )
    assert r.status_code == 201
    body = r.json()
    # Sans SMTP, l'email ne part pas : le lien est toujours renvoye.
    assert (body["email"], body["status"], body["email_sent"]) == (
        "bob@example.com",
        "pending",
        False,
    )
    assert "/inscription#" in body["link"]

    token = body["link"].split("#")[1]
    bob = TestClient(client.app)
    assert (
        bob.post("/auth/register", json={"token": token, "password": PASSWORD}).status_code == 201
    )

    listed = {i["email"]: i for i in client.get("/admin/invitations").json()}
    assert listed["bob@example.com"]["status"] == "used"
    assert "link" not in listed["bob@example.com"]


def test_inviter_un_compte_existant(client: TestClient, logged_in_as_admin: dict[str, str]) -> None:
    r = client.post("/admin/invitations", json={"email": "admin@example.com"})
    assert r.status_code == 409


def test_revoquer(client: TestClient, logged_in_as_admin: dict[str, str]) -> None:
    created = client.post("/admin/invitations", json={"email": "bob@example.com"}).json()
    assert client.delete(f"/admin/invitations/{created['id']}").status_code == 204
    assert client.get("/admin/invitations").json()[0]["status"] == "revoked"

    token = created["link"].split("#")[1]
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 404
    assert client.delete("/admin/invitations/999").status_code == 404


def test_revoquer_une_invitation_utilisee(
    client: TestClient, logged_in_as_admin: dict[str, str]
) -> None:
    created = client.post("/admin/invitations", json={"email": "bob@example.com"}).json()
    token = created["link"].split("#")[1]
    TestClient(client.app).post("/auth/register", json={"token": token, "password": PASSWORD})
    assert client.delete(f"/admin/invitations/{created['id']}").status_code == 409


def test_comptes_et_lien_de_reinitialisation(
    client: TestClient, logged_in_as_admin: dict[str, str]
) -> None:
    users = client.get("/admin/users").json()
    assert [(u["email"], u["is_admin"]) for u in users] == [("admin@example.com", True)]

    assert client.post("/admin/users/999/password-reset").status_code == 404
    r = client.post(f"/admin/users/{users[0]['id']}/password-reset")
    assert r.status_code == 200
    token = r.json()["link"].split("/mot-de-passe#")[1]
    reset = client.post(
        "/auth/password/reset", json={"token": token, "password": "nouveau-mot-de-passe"}
    )
    assert reset.status_code == 204
    # La reinitialisation ferme toutes les sessions du compte, celle-ci comprise.
    assert client.get("/admin/users").status_code == 401


def test_lien_de_reinitialisation_visible_du_titulaire(
    client: TestClient, engine: Engine, logged_in_as_admin: dict[str, str]
) -> None:
    # Regle : quand un admin cree un lien qui permet de changer le mot de passe
    # d'un compte, le titulaire le voit dans son propre journal, avec l'admin.
    admin_id = client.get("/users/me").json()["id"]
    bob, bob_id = bob_connecte(client, engine)
    assert client.post(f"/admin/users/{bob_id}/password-reset").status_code == 200
    activite = bob.get("/users/me/activity").json()
    assert activite[0]["action"] == "password_reset_link_received"
    assert activite[0]["detail"] == {"by_admin_id": admin_id}
    assert ("password_reset_link_created", admin_id) in actions(engine)


# ---------------------------------------------------------------- comptes
def bob_connecte(client: TestClient, engine: Engine) -> tuple[TestClient, int]:
    """Bob, testeur connecte sur son propre client ; renvoie aussi son id."""
    bob = TestClient(client.app)
    register(bob, engine, "bob@example.com")
    return bob, bob.get("/users/me").json()["id"]


def actions(engine: Engine) -> list[tuple[str, int | None]]:
    with Session(engine) as s:
        return [(a.action, a.user_id) for a in s.exec(select(AuditLog).order_by(col(AuditLog.id)))]


def test_desactiver_et_reactiver(
    client: TestClient, engine: Engine, logged_in_as_admin: dict[str, str]
) -> None:
    bob, bob_id = bob_connecte(client, engine)
    login = {"email": "bob@example.com", "password": PASSWORD}

    assert client.post(f"/admin/users/{bob_id}/deactivate").status_code == 204
    # Acces coupe tout de suite : session fermee, connexion refusee.
    assert bob.get("/users/me").status_code == 401
    assert bob.post("/auth/login", json=login).status_code == 401
    with Session(engine) as s:
        assert s.exec(select(UserSession).where(UserSession.user_id == bob_id)).all() == []
    listed = {u["email"]: u for u in client.get("/admin/users").json()}
    assert listed["bob@example.com"]["is_active"] is False

    assert client.post(f"/admin/users/{bob_id}/reactivate").status_code == 204
    assert bob.post("/auth/login", json=login).status_code == 200
    admin_id = client.get("/users/me").json()["id"]
    assert ("user_deactivated", admin_id) in actions(engine)
    assert ("user_reactivated", admin_id) in actions(engine)


@pytest.mark.parametrize("remove", ["deactivate", "delete"])
def test_un_admin_ecarte_ne_revient_pas_par_une_invitation(
    client: TestClient, engine: Engine, logged_in_as_admin: dict[str, str], remove: str
) -> None:
    """Il s'etait prepare une invitation d'administrateur. Celle d'un testeur, elle, reste."""
    chef = TestClient(client.app)
    register(chef, engine, "chef@example.com", is_admin=True)
    chef_id = chef.get("/users/me").json()["id"]
    tokens = [
        chef.post("/admin/invitations", json={"email": e, "is_admin": a}).json()["link"]
        for e, a in (("retour@example.com", True), ("testeur@example.com", False))
    ]
    if remove == "delete":
        assert client.delete(f"/admin/users/{chef_id}").status_code == 204
    else:
        assert client.post(f"/admin/users/{chef_id}/deactivate").status_code == 204
    codes = [
        TestClient(client.app)
        .post("/auth/register", json={"token": link.split("#")[1], "password": PASSWORD})
        .status_code
        for link in tokens
    ]
    assert codes == [404, 201]


def test_pas_sur_son_propre_compte(client: TestClient, logged_in_as_admin: dict[str, str]) -> None:
    me = client.get("/users/me").json()["id"]
    for r in (
        client.post(f"/admin/users/{me}/deactivate"),
        client.post(f"/admin/users/{me}/reactivate"),
        client.delete(f"/admin/users/{me}"),
    ):
        assert r.status_code == 409
        assert r.json()["error"]["message"] == "Impossible sur son propre compte"
    # Toujours connecte et admin.
    assert client.get("/admin/users").status_code == 200
    for r in (
        client.post("/admin/users/999/deactivate"),
        client.post("/admin/users/999/reactivate"),
        client.delete("/admin/users/999"),
    ):
        assert r.status_code == 404


def test_reserve_aux_admins_sur_les_comptes(client: TestClient, engine: Engine) -> None:
    register(client, engine, "alice@example.com")
    bob, bob_id = bob_connecte(client, engine)
    assert client.post(f"/admin/users/{bob_id}/deactivate").status_code == 403
    assert client.delete(f"/admin/users/{bob_id}").status_code == 403
    assert bob.get("/users/me").status_code == 200


def test_supprimer_un_compte(
    client: TestClient, engine: Engine, logged_in_as_admin: dict[str, str]
) -> None:
    bob, bob_id = bob_connecte(client, engine)
    assert client.post(f"/admin/users/{bob_id}/password-reset").status_code == 200

    assert client.delete(f"/admin/users/{bob_id}").status_code == 204
    assert bob.get("/users/me").status_code == 401
    assert [u["email"] for u in client.get("/admin/users").json()] == ["admin@example.com"]
    with Session(engine) as s:
        # Sessions et liens supprimes avec le compte, invitations de son email aussi.
        assert s.exec(select(UserSession).where(UserSession.user_id == bob_id)).all() == []
        assert s.exec(select(PasswordReset)).all() == []
        assert [i.email for i in s.exec(select(Invitation))] == ["admin@example.com"]
    # Journal garde, detache du compte supprime.
    admin_id = client.get("/users/me").json()["id"]
    assert ("register", None) in actions(engine)
    assert ("user_deleted", admin_id) in actions(engine)
    # L'email peut etre invite a nouveau.
    assert client.post("/admin/invitations", json={"email": "bob@example.com"}).status_code == 201


def test_suivi_des_testeurs(
    client: TestClient, engine: Engine, logged_in_as_admin: dict[str, str]
) -> None:
    _, bob_id = bob_connecte(client, engine)
    now = datetime.now(UTC)
    with Session(engine) as s:
        for days in (1, 2, 8):  # la derniere hors des 7 jours
            s.add(
                AuditLog(
                    user_id=bob_id,
                    action="volatility_analysis",
                    created_at=now - timedelta(days=days),
                )
            )
        s.commit()
    listed = {u["email"]: u for u in client.get("/admin/users").json()}
    assert listed["bob@example.com"]["analyses_7d"] == 2
    assert listed["admin@example.com"]["analyses_7d"] == 0
    # L'inscription compte comme connexion.
    assert listed["bob@example.com"]["last_login_at"] is not None

    with Session(engine) as s:
        for entry in s.exec(select(AuditLog).where(AuditLog.user_id == bob_id)):
            s.delete(entry)
        s.commit()
    listed = {u["email"]: u for u in client.get("/admin/users").json()}
    assert listed["bob@example.com"]["last_login_at"] is None
