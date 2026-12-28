"""Appairage de MetaTrader (docs/PONT-MT5.md, partie 3 ; docs/API.md, 8.1) : un code a usage
unique, valable 10 minutes, echange contre un jeton qui n'ouvre que le pont de ce trader."""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from time import sleep
from typing import Any

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from httpx import Response
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, select

from app.broker import pairing
from app.broker.pairing import bridge_of_token
from app.models import AuditLog, Mt5Bridge, User
from app.services import accounts
from tests.conftest import TEST_DATABASE_URL, register
from tests.gilet_outils import error_code

REFUSED = {"error": {"code": "unauthorized", "message": "Code invalide ou expire"}}


@pytest.fixture
def alice(client: TestClient, engine: Engine, mt5_redis: FakeRedis) -> TestClient:
    register(client, engine, "alice@example.com")
    return client


def new_code(client: TestClient) -> str:
    r = client.post("/mt5/pairing-code")
    assert r.status_code == 201
    code: str = r.json()["code"]
    return code


def pair(client: TestClient, code: str, **extra: Any) -> Response:
    return client.post("/bridge/pair", json={"protocol_version": 1, "code": code} | extra)


def token_works(engine: Engine, token: str) -> bool:
    with Session(engine) as s:
        return bridge_of_token(s, token) is not None


def actions(engine: Engine) -> list[str]:
    with Session(engine) as s:
        query = select(AuditLog.action).where(col(AuditLog.action).startswith("mt5"))
        return list(s.exec(query.order_by(col(AuditLog.id))))


def test_du_code_au_jeton(alice: TestClient, engine: Engine) -> None:
    state = alice.get("/mt5/bridge").json()
    assert (state["paired"], state["paired_at"]) == (False, None)
    before = datetime.now(UTC)
    shown = alice.post("/mt5/pairing-code").json()
    # Lisible et sans caractere ambigu : il est recopie a la main.
    assert re.fullmatch(r"[2-9A-HJKMNP-Z]{4}-[2-9A-HJKMNP-Z]{4}", shown["code"])
    lifetime = datetime.fromisoformat(shown["expires_at"]) - before
    assert timedelta(minutes=10) <= lifetime < timedelta(minutes=10, seconds=5)

    r = pair(alice, shown["code"])
    assert r.status_code == 200
    assert r.json()["poll_interval_ms"] == 1000
    token = r.json()["token"]
    assert token_works(engine, token)
    assert alice.get("/mt5/bridge").json()["paired"] is True
    assert actions(engine) == ["mt5_paired"]
    # Une copie de la base ou de Redis ne donne ni jeton ni code.
    with Session(engine) as s:
        assert token not in str(s.exec(select(Mt5Bridge)).one().model_dump())


def test_l_ea_n_a_besoin_d_aucune_session(alice: TestClient) -> None:
    code = new_code(alice)
    alice.cookies.clear()
    assert pair(alice, code).status_code == 200


@pytest.mark.parametrize("typed", ["{}", " {} ", "minuscules", "sans tiret"])
def test_la_saisie_du_code_est_tolerante(alice: TestClient, typed: str) -> None:
    code = new_code(alice)
    typed = {"minuscules": code.lower(), "sans tiret": code.replace("-", "")}.get(
        typed, typed.format(code)
    )
    assert pair(alice, typed).status_code == 200


def test_un_code_ne_sert_qu_une_fois(alice: TestClient, engine: Engine) -> None:
    code = new_code(alice)
    token = pair(alice, code).json()["token"]
    assert pair(alice, code).json() == REFUSED
    assert token_works(engine, token)  # l'essai de trop ne coupe pas le pont


def test_la_meme_reponse_pour_tout_code_qui_ne_vaut_rien(
    alice: TestClient, mt5_redis: FakeRedis
) -> None:
    """Un message different dirait a celui qui essaie des codes qu'il en a trouve un vrai."""
    used = new_code(alice)
    pair(alice, used)
    replaced = new_code(alice)
    expired = new_code(alice)
    for key in mt5_redis.scan_iter("mt5:pairing:*"):
        assert 590 <= mt5_redis.ttl(key) <= 600  # Redis l'efface seul au bout de 10 minutes
        mt5_redis.pexpire(key, 1)
    sleep(0.01)
    for code in ("AAAA-AAAA", used, replaced, expired):
        r = pair(alice, code)
        assert (r.status_code, r.json()) == (401, REFUSED)
    assert alice.get("/mt5/bridge").json()["paired"] is True


def test_un_nouveau_code_annule_le_precedent(alice: TestClient) -> None:
    first, second = new_code(alice), new_code(alice)
    assert pair(alice, first).status_code == 401
    assert pair(alice, second).status_code == 200


def test_un_seul_metatrader_par_trader(alice: TestClient, engine: Engine) -> None:
    old = pair(alice, new_code(alice)).json()["token"]
    code = new_code(alice)
    assert token_works(engine, old)  # demander un code ne coupe rien
    new = pair(alice, code).json()["token"]
    assert (token_works(engine, old), token_works(engine, new)) == (False, True)


def test_deconnecter_metatrader(alice: TestClient, engine: Engine) -> None:
    token, waiting = pair(alice, new_code(alice)).json()["token"], new_code(alice)
    assert alice.delete("/mt5/bridge").status_code == 204
    assert not token_works(engine, token)
    assert pair(alice, waiting).status_code == 401  # le code en attente non plus
    assert alice.get("/mt5/bridge").json()["paired"] is False
    assert alice.delete("/mt5/bridge").status_code == 204  # rien a couper : pas une erreur
    assert actions(engine) == ["mt5_paired", "mt5_revoked"]


def test_chacun_son_pont(alice: TestClient, engine: Engine) -> None:
    alice_token = pair(alice, new_code(alice)).json()["token"]
    register(alice, engine, "bob@example.com")  # le client passe a la session de bob
    assert alice.get("/mt5/bridge").json()["paired"] is False
    bob_token = pair(alice, new_code(alice)).json()["token"]
    alice.delete("/mt5/bridge")
    assert (token_works(engine, alice_token), token_works(engine, bob_token)) == (True, False)


def test_un_compte_desactive_ne_garde_pas_son_pont(alice: TestClient, engine: Engine) -> None:
    token, code = pair(alice, new_code(alice)).json()["token"], new_code(alice)
    with Session(engine) as s:
        accounts.set_active(s, s.exec(select(User)).one(), False)
        s.commit()
    assert not token_works(engine, token)
    assert pair(alice, code).status_code == 401


def test_un_compte_supprime_emporte_son_pont(alice: TestClient, engine: Engine) -> None:
    pair(alice, new_code(alice))
    code = new_code(alice)
    with Session(engine) as s:
        s.exec(delete(User))
        s.commit()
        assert s.exec(select(Mt5Bridge)).all() == []
    assert pair(alice, code).status_code == 401


@pytest.mark.parametrize("version", [0, 2])
def test_un_pont_d_une_autre_version_doit_se_mettre_a_jour(alice: TestClient, version: int) -> None:
    """426 meme si ses autres champs ne sont pas les notres : une 422 ne dirait pas quoi faire."""
    code = new_code(alice)
    r = pair(alice, code, protocol_version=version, champ_futur=1)
    assert error_code(r) == (426, "upgrade_required")
    assert pair(alice, code).status_code == 200  # le code n'est pas perdu


@pytest.mark.parametrize(
    "body",
    [
        {"code": "K7QF-2M9X"},  # sans version
        {"protocol_version": 1},
        {"protocol_version": 1, "code": ""},
        {"protocol_version": 1, "code": "K" * 33},
        {"protocol_version": 1, "code": "K7QF-2M9X", "Code": "x"},
        ["K7QF-2M9X"],
    ],
)
def test_un_message_invalide_est_refuse(alice: TestClient, body: Any) -> None:
    assert error_code(alice.post("/bridge/pair", json=body)) == (422, "validation_error")


def test_deux_ponts_actifs_sont_impossibles_en_base(alice: TestClient, engine: Engine) -> None:
    pair(alice, new_code(alice))
    with Session(engine) as s:
        uid = s.exec(select(Mt5Bridge.user_id)).one()
        s.add(Mt5Bridge(user_id=uid, token_hash="x"))
        with pytest.raises(IntegrityError):
            s.commit()


def test_redis_arrete(alice: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def down(*_: object) -> None:
        raise RedisConnectionError

    monkeypatch.setattr(pairing, "create_code", down)
    monkeypatch.setattr(pairing, "_consume_code", down)
    # 503 : l'EA reessaie, au lieu de croire son code mauvais.
    assert error_code(alice.post("/mt5/pairing-code")) == (503, "service_unavailable")
    assert error_code(pair(alice, "K7QF-2M9X")) == (503, "service_unavailable")


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL absent")
def test_deux_ea_avec_le_meme_code_n_ont_qu_un_jeton(alice: TestClient, engine: Engine) -> None:
    code, start = new_code(alice), Barrier(6)

    def send(_: int) -> int:
        start.wait(timeout=10)
        return pair(alice, code).status_code

    with ThreadPoolExecutor(6) as pool:
        assert sorted(pool.map(send, range(6))) == [200] + [401] * 5
    assert actions(engine) == ["mt5_paired"]
