"""Suivre un actif de plus, ou arreter : commandes d'exploitation (python -m app.cli)."""

from typing import Any

import httpx
import pytest
from sqlalchemy import Engine
from sqlmodel import Session, select

from app import cli
from app.models import Asset, AuditLog
from app.services.market import active_symbols
from tests.gilet_outils import BTC, seed_position


class FakeBinance:
    """Repond comme GET /api/v3/exchangeInfo?symbol=."""

    def __init__(self) -> None:
        self.pairs: dict[str, dict[str, str]] = {}
        self.calls: list[str] = []
        self.down = False

    def lists(self, symbol: str, base: str, quote: str, status: str = "TRADING") -> None:
        self.pairs[symbol] = {
            "symbol": symbol,
            "status": status,
            "baseAsset": base,
            "quoteAsset": quote,
        }

    def answer(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v3/exchangeInfo"
        symbol = request.url.params["symbol"]
        self.calls.append(symbol)
        if self.down:
            raise httpx.ConnectError("injoignable")
        if symbol not in self.pairs:
            return httpx.Response(400, json={"code": -1121, "msg": "Invalid symbol."})
        return httpx.Response(200, json={"symbols": [self.pairs[symbol]]})


@pytest.fixture
def binance(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> FakeBinance:
    fake = FakeBinance()
    fake.lists("LTCUSDC", "LTC", "USDC")
    transport = httpx.MockTransport(fake.answer)
    monkeypatch.setattr(cli, "engine", engine)
    monkeypatch.setattr(
        cli, "binance_client", lambda: httpx.Client(transport=transport, base_url="http://binance")
    )
    return fake


def followed(engine: Engine) -> list[str]:
    with Session(engine) as s:
        return active_symbols(s)


def audited(engine: Engine) -> list[tuple[str, Any]]:
    with Session(engine) as s:
        return [(a.action, a.detail) for a in s.exec(select(AuditLog))]


def test_suivre_un_nouvel_actif(binance: FakeBinance, engine: Engine) -> None:
    cli.main(["suivre", "LTCUSDC", "--nom", "Litecoin"])
    with Session(engine) as s:
        asset = s.exec(select(Asset)).one()
    assert (asset.symbol, asset.base, asset.quote, asset.name) == (
        "LTCUSDC",
        "LTC",
        "USDC",
        "Litecoin",
    )
    assert (asset.type, asset.source, asset.is_active) == ("crypto", "binance", True)
    assert followed(engine) == ["LTCUSDC"]  # ce que lisent la collecte et les prix en direct
    assert audited(engine) == [("asset_followed", {"symbol": "LTCUSDC", "cli": True})]


def test_sans_nom_celui_de_l_actif_de_base(binance: FakeBinance, engine: Engine) -> None:
    cli.main(["suivre", "ltcusdc"])  # minuscules acceptees
    with Session(engine) as s:
        assert s.exec(select(Asset.name)).one() == "LTC"


def test_une_autre_devise_est_refusee(binance: FakeBinance, engine: Engine) -> None:
    """Le capital et les limites sont en USDC : un montant en euros serait compte comme tel."""
    binance.lists("LTCEUR", "LTC", "EUR")
    with pytest.raises(SystemExit, match="USDC"):
        cli.main(["suivre", "LTCEUR"])
    assert followed(engine) == []


def test_un_ancien_actif_en_euros_ne_revient_pas(binance: FakeBinance, engine: Engine) -> None:
    binance.lists("BTCEUR", "BTC", "EUR")
    with Session(engine) as s:
        s.add(Asset(symbol="BTCEUR", base="BTC", quote="EUR", name="Bitcoin", is_active=False))
        s.commit()
    with pytest.raises(SystemExit, match="USDC"):
        cli.main(["suivre", "BTCEUR"])
    assert followed(engine) == []


@pytest.mark.parametrize(
    ("symbol", "message"),
    [("ZZZUSDC", "inconnu"), ("OLDUSDC", "BREAK"), ("LTC/USDC", "invalide"), ("", "invalide")],
)
def test_symbole_refuse(binance: FakeBinance, engine: Engine, symbol: str, message: str) -> None:
    binance.lists("OLDUSDC", "OLD", "USDC", status="BREAK")  # plus cote : aucun prix n'arriverait
    with pytest.raises(SystemExit, match=message):
        cli.main(["suivre", symbol])
    assert followed(engine) == []
    assert audited(engine) == []


def test_binance_injoignable(binance: FakeBinance, engine: Engine) -> None:
    binance.down = True
    with pytest.raises(SystemExit, match="Binance"):
        cli.main(["suivre", "LTCUSDC"])
    assert followed(engine) == []


def test_arreter_puis_reprendre(binance: FakeBinance, engine: Engine) -> None:
    cli.main(["suivre", "LTCUSDC", "--nom", "Litecoin"])
    cli.main(["arreter", "LTCUSDC"])
    assert followed(engine) == []
    cli.main(["suivre", "LTCUSDC"])  # la meme ligne, et son nom reste
    with Session(engine) as s:
        assert s.exec(select(Asset.name)).one() == "Litecoin"
    assert followed(engine) == ["LTCUSDC"]
    assert [action for action, _ in audited(engine)] == [
        "asset_followed",
        "asset_unfollowed",
        "asset_followed",
    ]


def test_deja_dans_l_etat_demande(binance: FakeBinance, engine: Engine, capsys: Any) -> None:
    cli.main(["suivre", "LTCUSDC"])
    cli.main(["suivre", "LTCUSDC"])
    assert "deja suivi" in capsys.readouterr().out
    assert len(audited(engine)) == 1


def test_arreter_un_actif_inconnu(binance: FakeBinance) -> None:
    with pytest.raises(SystemExit, match="pas suivi"):
        cli.main(["arreter", "LTCUSDC"])


def test_arreter_avec_des_positions_ouvertes(
    trader: Any, binance: FakeBinance, engine: Engine
) -> None:
    """Sans prix en direct, leur stop ne se declencherait plus : il faut le vouloir."""
    seed_position(engine)
    seed_position(engine, exit_price=1_000)  # fermee : ne compte pas
    with pytest.raises(SystemExit, match="1 position"):
        cli.main(["arreter", BTC])
    assert BTC in followed(engine)
    cli.main(["arreter", BTC, "--forcer"])
    assert BTC not in followed(engine)


def test_lister(binance: FakeBinance, engine: Engine, capsys: Any) -> None:
    cli.main(["actifs"])
    assert "Aucun actif" in capsys.readouterr().out
    binance.lists("ADAUSDC", "ADA", "USDC")
    cli.main(["suivre", "LTCUSDC", "--nom", "Litecoin"])
    cli.main(["suivre", "ADAUSDC"])
    cli.main(["arreter", "ADAUSDC"])
    capsys.readouterr()
    cli.main(["actifs"])
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == ["ADAUSDC", "LTCUSDC"]
    assert "arrete" in lines[0]
    assert lines[1].split() == ["LTCUSDC", "suivi", "Litecoin", "aucune", "bougie"]
