"""Une valeur que PostgreSQL refuse est une erreur du client, jamais une 500.

SQLite accepte certaines de ces valeurs : sur lui, ces tests verifient seulement
que l'API les arrete avant la base."""

import pytest
from fastapi.testclient import TestClient

TOO_BIG = 2**31  # premier entier refuse par une colonne INTEGER


@pytest.mark.parametrize("row_id", [TOO_BIG, 2**63, -(2**31) - 1])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("DELETE", "/admin/invitations/{}"),
        ("DELETE", "/admin/users/{}"),
        ("POST", "/admin/users/{}/deactivate"),
        ("POST", "/admin/users/{}/reactivate"),
        ("POST", "/admin/users/{}/password-reset"),
    ],
)
def test_identifiant_hors_de_la_base(
    client: TestClient, admin_headers: dict[str, str], method: str, path: str, row_id: int
) -> None:
    r = client.request(method, path.format(row_id))
    assert (r.status_code, r.json()["error"]["code"]) == (422, "validation_error")


def test_le_plus_grand_identifiant_possible_est_seulement_inconnu(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    assert client.delete(f"/admin/users/{TOO_BIG - 1}").status_code == 404


def test_connexion_avec_un_octet_nul(client: TestClient, auth_headers: dict[str, str]) -> None:
    # 401 et non 422 : un email qui n'est celui de personne, comme les autres.
    r = client.post("/auth/login", json={"email": "alice\x00@example.com", "password": "x"})
    assert r.status_code == 401


def test_octet_nul_refuse_dans_un_email(client: TestClient, admin_headers: dict[str, str]) -> None:
    body = {"email": "bob\x00@example.com"}
    assert client.post("/auth/password/forgot", json=body).status_code == 422
    assert client.post("/admin/invitations", json=body).status_code == 422


def test_type_d_analyse_illisible(client: TestClient, auth_headers: dict[str, str]) -> None:
    assert client.get("/analysis/results", params={"kind": "\x00"}).status_code == 422
    assert client.get("/analysis/results", params={"kind": "volatility_cone"}).status_code == 200
