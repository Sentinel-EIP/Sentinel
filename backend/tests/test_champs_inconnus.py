"""Un champ inconnu est refuse, pas ignore (docs/API.md, partie 5). Un front qui oublie de
convertir « stopPrice » en « stop_price » ouvrirait sinon une position sans stop."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.gilet_outils import BTC, error_code, seed_position

# Les demandes du trader, et les messages de MetaTrader.
STRICT = ("/risk", "/portfolio", "/mt5", "/bridge")
# Sans stop, toute la position est a risque : l'ouvrir demande une confirmation.
ORDER = {
    "symbol": BTC,
    "side": "long",
    "quantity": 1,
    "acknowledge_warnings": True,
    "client_order_id": "c7f1e2a4-0b6d-4a8e-9d55-3f2b1c9e7a10",
}


@pytest.mark.parametrize(
    ("method", "path", "body", "unknown"),
    [
        ("POST", "/risk/check", ORDER | {"stopPrice": 950}, "stopPrice"),
        ("POST", "/portfolio/positions", ORDER | {"stopPrice": 950}, "stopPrice"),
        ("PUT", "/portfolio/account", {"capital": 5_000, "currency": "EUR"}, "currency"),
        (
            "PUT",
            "/risk/rules/max_daily_loss_pct",
            {"value": 2, "mode": "block", "enabled": False},
            "enabled",
        ),
    ],
)
def test_le_champ_inconnu_est_nomme_et_rien_ne_change(
    trader: TestClient, method: str, path: str, body: dict[str, Any], unknown: str
) -> None:
    def state() -> list[Any]:
        paths = ("/portfolio/account", "/portfolio/positions", "/risk/rules", "/risk/checks")
        return [trader.get(p).json() for p in paths]

    before = state()
    r = trader.request(method, path, json=body)
    assert error_code(r) == (422, "validation_error")
    [detail] = r.json()["error"]["details"]
    assert detail["loc"] == ["body", unknown]
    assert state() == before
    # La meme demande sans ce champ passe : c'est bien lui qui etait refuse.
    known = {name: value for name, value in body.items() if name != unknown}
    assert trader.request(method, path, json=known).status_code in (200, 201)


def test_le_controle_accepte_le_corps_de_l_ouverture(trader: TestClient) -> None:
    """Le front envoie le meme corps aux deux routes. Controler n'ouvre rien."""
    assert trader.post("/risk/check", json=ORDER).status_code == 200
    assert trader.get("/portfolio/positions").json() == []


def test_fermer_une_partie_de_la_position_est_refuse(trader: TestClient, engine: Engine) -> None:
    close = f"/portfolio/positions/{seed_position(engine)}/close"
    assert error_code(trader.post(close, json={"quantity": 0.1})) == (422, "validation_error")
    assert trader.get("/portfolio/positions").json()[0]["status"] == "open"
    assert trader.post(close, json={}).status_code == 200


def test_toutes_les_demandes_du_gilet_refusent_un_champ_inconnu(client: TestClient) -> None:
    """Une nouvelle route du gilet doit suivre la meme regle."""
    spec = client.get("/openapi.json").json()
    lenient = []
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            if path.startswith(STRICT) and "requestBody" in operation:
                body = operation["requestBody"]["content"]["application/json"]["schema"]
                # Un corps facultatif s'ecrit anyOf : le modele, ou null.
                [ref] = [s["$ref"] for s in body.get("anyOf", [body]) if "$ref" in s]
                schema = spec["components"]["schemas"][ref.rsplit("/", 1)[-1]]
                if schema.get("additionalProperties") is not False:
                    lenient.append(f"{method.upper()} {path}")
    assert lenient == []
