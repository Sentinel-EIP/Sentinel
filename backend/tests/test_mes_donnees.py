"""Le trader emporte ses donnees et supprime son compte lui-meme (RGPD, articles 15, 17 et 20)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, select

from app.api.deps import SESSION_COOKIE
from app.models import (
    AiResult,
    AuditLog,
    Invitation,
    PaperAccount,
    Position,
    PositionChange,
    RiskCheck,
    RiskRule,
    User,
    UserSession,
)
from app.services import personal_data
from tests.conftest import PASSWORD, invite, register
from tests.gilet_outils import SAFE_ORDER_BODY, declare_capital, error_code

ALICE, BOB = "alice@example.com", "bob@example.com"
DELETE, EXPORT = "/users/me/delete", "/users/me/export"
PERSONAL = (PaperAccount, RiskRule, Position, PositionChange, RiskCheck, UserSession)


def use_the_gilet(client: TestClient, engine: Engine) -> None:
    """Une ligne au moins dans chaque table qui appartient au trader connecte."""
    declare_capital(client)
    client.put("/risk/rules/max_daily_trades", json={"value": 3, "mode": "block"})
    position = client.post("/portfolio/positions", json=SAFE_ORDER_BODY).json()["id"]
    r = client.patch(f"/portfolio/positions/{position}", json={"stop_price": 960})
    assert r.status_code == 200, r.text
    email = client.get("/users/me").json()["email"]
    with Session(engine) as s:
        user_id = s.exec(select(User.id).where(User.email == email)).one()
        s.add(
            AiResult(
                kind="volatility_cone",
                symbol="BTCUSDC",
                model_version="test",
                confidence=0.7,
                explanation=f"analyse de {email}",
                requested_by=user_id,
            )
        )
        s.commit()


@pytest.fixture
def two_traders(trader: TestClient, engine: Engine) -> TestClient:
    """Alice et Bob ont chacun des donnees partout, et chacun son navigateur. Celui d'Alice."""
    use_the_gilet(trader, engine)
    bob = TestClient(trader.app)
    register(bob, engine, BOB)
    use_the_gilet(bob, engine)
    log_in(trader, ALICE)
    return trader


def log_in(client: TestClient, email: str) -> int:
    body = {"email": email, "password": PASSWORD}
    return client.post("/auth/login", json=body).status_code


def owners(engine: Engine, model: Any) -> set[int]:
    with Session(engine) as s:
        return set(s.exec(select(model.user_id)))


def user_id(engine: Engine, email: str) -> int | None:
    with Session(engine) as s:
        return s.exec(select(User.id).where(User.email == email)).first()


# ---------------------------------------------------------------- suppression
def test_supprimer_son_compte_efface_ses_donnees_et_pas_celles_des_autres(
    two_traders: TestClient, engine: Engine
) -> None:
    alice, bob = user_id(engine, ALICE), user_id(engine, BOB)
    for model in PERSONAL:
        assert owners(engine, model) == {alice, bob}, model.__name__

    r = two_traders.post(DELETE, json={"current_password": PASSWORD})

    assert r.status_code == 204
    assert user_id(engine, ALICE) is None
    for model in PERSONAL:
        assert owners(engine, model) == {bob}, model.__name__


def test_apres_la_suppression_plus_aucun_acces(two_traders: TestClient, engine: Engine) -> None:
    other = TestClient(two_traders.app)  # un autre poste, connecte lui aussi
    assert log_in(other, ALICE) == 200
    r = two_traders.post(DELETE, json={"current_password": PASSWORD})
    # Le navigateur recoit l'ordre d'oublier son cookie, et le cookie seul n'ouvre plus rien.
    assert f'{SESSION_COOKIE}=""' in r.headers["set-cookie"]
    assert SESSION_COOKIE not in two_traders.cookies
    assert other.get("/users/me").status_code == 401
    assert log_in(other, ALICE) == 401


def test_le_journal_garde_la_suppression_sans_dire_de_qui(
    two_traders: TestClient, engine: Engine
) -> None:
    alice = user_id(engine, ALICE)
    two_traders.post(DELETE, json={"current_password": PASSWORD})
    with Session(engine) as s:
        entry = s.exec(select(AuditLog).where(AuditLog.action == "account_deleted")).one()
        assert (entry.user_id, entry.detail) == (None, {"target_user_id": alice})
        assert ALICE not in str([log.detail for log in s.exec(select(AuditLog))])
        assert s.exec(select(Invitation).where(Invitation.email == ALICE)).all() == []


def test_mauvais_mot_de_passe_rien_n_est_supprime(two_traders: TestClient, engine: Engine) -> None:
    """Une session laissee ouverte ou volee ne suffit pas a tout effacer."""
    alice = user_id(engine, ALICE)
    r = two_traders.post(DELETE, json={"current_password": "pas-le-bon"})
    assert error_code(r) == (400, "bad_request")
    assert alice in owners(engine, Position)
    assert two_traders.get("/users/me").status_code == 200
    actions = [entry["action"] for entry in two_traders.get("/users/me/activity").json()]
    assert "account_deletion_failed" in actions


@pytest.mark.parametrize("body", [None, {}, {"current_password": ""}])
def test_sans_mot_de_passe(trader: TestClient, body: dict[str, str] | None) -> None:
    assert trader.post(DELETE, json=body).status_code == 422
    assert trader.get("/users/me").status_code == 200


def test_un_admin_ne_supprime_pas_son_propre_compte(
    client: TestClient, engine: Engine, logged_in_as_admin: dict[str, str]
) -> None:
    """Meme regle que dans /admin : il reste toujours au moins un administrateur."""
    r = client.post(DELETE, json={"current_password": PASSWORD})
    assert error_code(r) == (409, "conflict")
    assert user_id(engine, "admin@example.com") is not None


def test_on_peut_revenir_avec_une_nouvelle_invitation(
    two_traders: TestClient, engine: Engine
) -> None:
    two_traders.post(DELETE, json={"current_password": PASSWORD})
    token = invite(engine, ALICE)
    r = two_traders.post("/auth/register", json={"token": token, "password": PASSWORD})
    assert r.status_code == 201
    assert two_traders.get("/portfolio/positions").json() == []  # rien de l'ancien compte


# ---------------------------------------------------------------- export
def test_exporter_toutes_ses_donnees(two_traders: TestClient, engine: Engine) -> None:
    r = two_traders.get(EXPORT)
    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="sentinel-mes-donnees.json"'
    assert r.headers["cache-control"] == "no-store"
    data = r.json()
    assert data["account"]["email"] == ALICE
    assert data["paper_accounts"][0]["capital"] == 10_000
    assert [(rule["kind"], rule["value"]) for rule in data["risk_rules"]] == [
        ("max_daily_trades", 3)
    ]
    assert [(p["symbol"], p["stop_price"]) for p in data["positions"]] == [("BTCUSDC", 960)]
    assert [c["new_stop_price"] for c in data["position_changes"]] == [960]
    assert [c["decision"] for c in data["risk_checks"]] == ["ok"]
    assert [a["explanation"] for a in data["ai_results"]] == [f"analyse de {ALICE}"]
    assert {"register", "login"} <= {entry["action"] for entry in data["audit_logs"]}
    assert len(data["invitations"]) == 1
    assert data["positions"][0]["opened_at"].endswith("Z")  # UTC, comme tout le contrat


def test_l_export_ne_contient_rien_d_un_autre(two_traders: TestClient, engine: Engine) -> None:
    text = two_traders.get(EXPORT).text
    assert BOB not in text
    with Session(engine) as s:
        bob = select(Position.id).where(Position.user_id == user_id(engine, BOB))
        bob_position = s.exec(bob).one()
    assert bob_position not in [p["id"] for p in two_traders.get(EXPORT).json()["positions"]]


def test_l_export_ne_contient_aucun_secret(two_traders: TestClient, engine: Engine) -> None:
    text = two_traders.get(EXPORT).text
    with Session(engine) as s:
        user = s.exec(select(User).where(User.email == ALICE)).one()
        hashes = [user.password_hash, *s.exec(select(UserSession.token_hash))]
        hashes += s.exec(select(Invitation.token_hash))
    assert not [h for h in hashes if h in text]
    assert "hash" not in text


def test_exporter_un_compte_qui_n_a_encore_rien_fait(
    client: TestClient, logged_in_as_alice: dict[str, str]
) -> None:
    data = client.get(EXPORT).json()
    assert data["account"]["email"] == ALICE
    assert data["paper_accounts"] == data["positions"] == data["risk_checks"] == []


def test_l_export_est_au_journal(trader: TestClient) -> None:
    """Si quelqu'un d'autre se sert de la session, le trader le voit."""
    trader.get(EXPORT)
    assert trader.get("/users/me/activity").json()[0]["action"] == "data_exported"


def linked_to_an_account() -> set[str]:
    """Les tables reliees a `users` par une cle, directement ou par une autre table."""
    linked = {"users"}
    while True:
        more = {
            table.name
            for table in SQLModel.metadata.tables.values()
            for key in table.foreign_keys
            if key.column.table.name in linked
        }
        if more <= linked:
            return linked - {"users"}
        linked |= more


def test_aucune_table_oubliee() -> None:
    """Une table ajoutee et reliee a un compte doit etre exportee, ou ecartee avec une raison
    ecrite dans personal_data.NOT_EXPORTED."""
    exported = {str(model.__tablename__) for model in personal_data.EXPORTED}
    assert linked_to_an_account() - exported - set(personal_data.NOT_EXPORTED) == set()


def test_aucun_champ_secret_exporte() -> None:
    """Le nom d'une colonne suffit a la reperer : une empreinte ajoutee plus tard ne part pas."""
    models: list[type[SQLModel]] = [User, Invitation, *personal_data.EXPORTED]
    for model in models:
        fields = set(model.model_fields) - personal_data.HIDDEN
        words = ("hash", "token", "secret", "password")
        assert [f for f in fields if any(w in f for w in words)] == [], model.__tablename__
