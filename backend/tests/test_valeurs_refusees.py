"""Une valeur que PostgreSQL refuse est une erreur du client, jamais une 500.

SQLite accepte certaines de ces valeurs : la connexion avec un octet nul et l'email qui
s'allonge ne prouvent quelque chose que sur PostgreSQL (la CI)."""

import smtplib

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services import email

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
    client: TestClient, logged_in_as_admin: dict[str, str], method: str, path: str, row_id: int
) -> None:
    r = client.request(method, path.format(row_id))
    assert (r.status_code, r.json()["error"]["code"]) == (422, "validation_error")


def test_le_plus_grand_identifiant_possible_est_seulement_inconnu(
    client: TestClient, logged_in_as_admin: dict[str, str]
) -> None:
    assert client.delete(f"/admin/users/{TOO_BIG - 1}").status_code == 404


def test_connexion_avec_un_octet_nul(
    client: TestClient, logged_in_as_alice: dict[str, str]
) -> None:
    # 401 et non 422 : un email qui n'est celui de personne, comme les autres.
    r = client.post("/auth/login", json={"email": "alice\x00@example.com", "password": "x"})
    assert r.status_code == 401


def test_octet_nul_refuse_dans_un_email(
    client: TestClient, logged_in_as_admin: dict[str, str]
) -> None:
    body = {"email": "bob\x00@example.com"}
    assert client.post("/auth/password/forgot", json=body).status_code == 422
    assert client.post("/admin/invitations", json=body).status_code == 422


@pytest.mark.parametrize(
    "address",
    [
        "a\x1cb@x.fr",  # caractere de controle : refuse par un en-tete d'email
        "a\x7fb@x.fr",
        "a@[.x",
        # Mal collees : l'email partirait a bob, mais bob@example.com ne pourrait pas se
        # connecter au compte cree.
        "<bob@example.com>",
        "Bob<bob@example.com>",
        "bob@example.com,",
        "bob@example.com;",
        "mailto:bob@example.com",
        '"bob"@example.com',
        "bob@example.com.",
        "alice@example.com,bob@example.com",
        # 212 caracteres, mais 412 une fois en minuscules : la colonne en tient 254.
        "\u0130" * 200 + "@example.com",
    ],
)
def test_adresse_impossible_refusee_avant_la_base(
    client: TestClient, logged_in_as_admin: dict[str, str], address: str
) -> None:
    r = client.post("/admin/invitations", json={"email": address})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "validation_error")
    [own] = client.get("/admin/invitations").json()  # celle de l'admin, rien d'autre
    assert own["email"] == "admin@example.com"


@pytest.mark.parametrize(
    "address", ["prenom.nom+beta@sous.domaine.fr", "\u00e9l\u00e9onore@example.com", "O'Neil@x.io"]
)
def test_les_adresses_ordinaires_passent(
    client: TestClient, logged_in_as_admin: dict[str, str], address: str
) -> None:
    r = client.post("/admin/invitations", json={"email": address})
    assert (r.status_code, r.json()["email"]) == (201, address.lower())


def test_une_adresse_que_l_email_ne_sait_pas_ecrire_ne_fait_pas_tomber_l_envoi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Dernier filet : l'invitation est deja enregistree, l'admin doit recevoir son lien.
    def no_network(*_: object, **__: object) -> None:
        raise OSError("aucun envoi pendant les tests")

    monkeypatch.setattr(get_settings(), "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(smtplib, "SMTP", no_network)
    assert email.send("a@[.x", "Sujet", "Texte") is False
    assert email.send("a\nb@x.fr", "Sujet", "Texte") is False
    assert email.send("bob@example.com,<", "Sujet", "Texte") is False  # IndexError
    assert email.send("(\u00e9~)..@\xad.+", "Sujet", "Texte") is False  # TypeError


def test_type_d_analyse_illisible(client: TestClient, logged_in_as_alice: dict[str, str]) -> None:
    assert client.get("/analysis/results", params={"kind": "\x00"}).status_code == 422
    for kind in ("volatility_cone", "Var_95"):
        assert client.get("/analysis/results", params={"kind": kind}).status_code == 200
