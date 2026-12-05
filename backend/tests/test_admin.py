"""Administration de la beta : invitations, comptes, lien de reinitialisation."""

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.conftest import PASSWORD, register


def test_reserve_aux_admins(client: TestClient, engine: Engine) -> None:
    assert client.get("/admin/invitations").status_code == 401
    register(client, engine, "alice@example.com")
    r = client.get("/admin/invitations")
    assert r.status_code == 403
    assert r.json()["error"]["message"] == "Reserve aux administrateurs"
    assert client.post("/admin/invitations", json={"email": "x@example.com"}).status_code == 403


def test_inviter_et_s_inscrire(client: TestClient, admin_headers: dict[str, str]) -> None:
    r = client.post("/admin/invitations", json={"email": "Bob@Example.com"}, headers=admin_headers)
    assert r.status_code == 201
    body = r.json()
    # Sans SMTP, l'email ne part pas : le lien est toujours renvoye.
    assert (body["email"], body["status"], body["email_sent"]) == (
        "bob@example.com",
        "en_attente",
        False,
    )
    assert "/inscription#" in body["link"]

    token = body["link"].split("#")[1]
    bob = TestClient(client.app)
    assert (
        bob.post("/auth/register", json={"token": token, "password": PASSWORD}).status_code == 201
    )

    listed = {i["email"]: i for i in client.get("/admin/invitations").json()}
    assert listed["bob@example.com"]["status"] == "utilisee"
    assert "link" not in listed["bob@example.com"]


def test_inviter_un_compte_existant(client: TestClient, admin_headers: dict[str, str]) -> None:
    r = client.post("/admin/invitations", json={"email": "admin@example.com"})
    assert r.status_code == 409


def test_revoquer(client: TestClient, admin_headers: dict[str, str]) -> None:
    created = client.post("/admin/invitations", json={"email": "bob@example.com"}).json()
    assert client.delete(f"/admin/invitations/{created['id']}").status_code == 204
    assert client.get("/admin/invitations").json()[0]["status"] == "revoquee"

    token = created["link"].split("#")[1]
    r = client.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 404
    assert client.delete("/admin/invitations/999").status_code == 404


def test_revoquer_une_invitation_utilisee(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    created = client.post("/admin/invitations", json={"email": "bob@example.com"}).json()
    token = created["link"].split("#")[1]
    TestClient(client.app).post("/auth/register", json={"token": token, "password": PASSWORD})
    assert client.delete(f"/admin/invitations/{created['id']}").status_code == 409


def test_comptes_et_lien_de_reinitialisation(
    client: TestClient, admin_headers: dict[str, str]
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
