"""Les exemples de la page de l'API (/docs) marchent vraiment (#351).

Capital de 10 000 et reglages par defaut : ce que voit quelqu'un qui essaie le gilet."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.risk.limits import BOUNDS, LimitKind
from tests.gilet_outils import BTC, FakeFeed, error_code

GILET = ("/risk", "/portfolio")


def bodies() -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Chaque route du gilet qui recoit un corps : methode, chemin, {nom: exemple}."""
    spec = app.openapi()
    for path, methods in spec["paths"].items():
        for method, route in methods.items():
            if path.startswith(GILET) and "requestBody" in route:
                content = route["requestBody"]["content"]["application/json"]
                yield method, path, _examples(spec, content)


def _examples(spec: dict[str, Any], content: dict[str, Any]) -> dict[str, Any]:
    if "examples" in content:
        return {name: e["value"] for name, e in content["examples"].items()}
    # Sinon, un exemple par champ : Swagger les assemble, et invente ceux qui manquent.
    model = spec["components"]["schemas"][content["schema"]["$ref"].rsplit("/", 1)[1]]
    fields = {k: f["examples"][0] for k, f in model["properties"].items() if "examples" in f}
    return {"champs": fields} if fields.keys() >= set(model.get("required", ())) else {}


def examples_of(wanted: str) -> dict[str, Any]:
    [found] = [e for method, path, e in bodies() if f"{method} {path}" == wanted]
    return found


def test_chaque_route_du_gilet_a_un_exemple() -> None:
    without = [f"{method} {path}" for method, path, examples in bodies() if not examples]
    assert without == []


def test_le_capital_en_exemple_est_celui_des_autres_exemples(trader: TestClient) -> None:
    [body] = examples_of("put /portfolio/account").values()
    assert trader.put("/portfolio/account", json=body).json()["capital"] == 10_000


@pytest.mark.parametrize("price", [20_000, 49_800, 100_000])
def test_le_premier_exemple_ouvre_une_position(
    trader: TestClient, feed: FakeFeed, price: float
) -> None:
    feed.set_price(BTC, price)
    first = next(iter(examples_of("post /risk/check").values()))
    assert trader.post("/risk/check", json=first).json()["decision"] == "ok"
    first = next(iter(examples_of("post /portfolio/positions").values()))
    assert trader.post("/portfolio/positions", json=first).status_code == 201


def test_les_autres_exemples_font_ce_qu_ils_annoncent(trader: TestClient, feed: FakeFeed) -> None:
    feed.set_price(BTC, 49_800)
    checks = examples_of("post /risk/check")
    decisions = {
        name: trader.post("/risk/check", json=body).json()["decision"]
        for name, body in checks.items()
    }
    assert decisions == {"petite": "ok", "stop": "ok", "risquee": "warn", "enorme": "block"}

    opened = examples_of("post /portfolio/positions")
    risky = trader.post("/portfolio/positions", json=opened["risquee"])
    assert error_code(risky) == (409, "risk_warning")
    assert trader.post("/portfolio/positions", json=opened["confirmee"]).status_code == 201


def test_chaque_limite_accepte_un_des_exemples() -> None:
    values = [body["value"] for body in examples_of("put /risk/rules/{kind}").values()]
    assert [k for k in LimitKind if not any(BOUNDS[k].accepts(v) for v in values)] == []
