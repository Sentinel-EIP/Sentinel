"""Actifs suivis : en ajouter un ou arreter d'en suivre un (python -m app.cli).

La collecte des bougies et les prix en direct relisent la table `assets` d'eux-memes : aucun
service n'est a redemarrer. Les fonctions n'appellent pas commit : l'appelant valide.
"""

from typing import Any

import httpx
from sqlmodel import Session, col, func, select

from app.models import Asset, Candle, Position
from app.services import audit

# Le capital, les limites et les gains sont en USDC (docs/API.md, partie 7). Rien ne convertit :
# le montant d'une paire en euros serait compte comme des USDC.
QUOTE = "USDC"


class AssetRefusedError(Exception):
    """L'actif ne peut pas etre suivi, ou plus etre arrete ; le message dit pourquoi."""


def find(session: Session, symbol: str) -> Asset | None:
    return session.exec(select(Asset).where(Asset.symbol == symbol)).first()


def _listed_on_binance(client: httpx.Client, symbol: str) -> dict[str, Any]:
    """La paire chez Binance, si elle est cotee en ce moment et dans la bonne devise."""
    try:
        response = client.get("/api/v3/exchangeInfo", params={"symbol": symbol})
        if response.status_code == 400:  # « Invalid symbol »
            raise AssetRefusedError(f"{symbol} est inconnu de Binance")
        response.raise_for_status()
        pair: dict[str, Any] = response.json()["symbols"][0]
    except httpx.HTTPError as exc:
        raise AssetRefusedError(
            f"Binance ne repond pas ({type(exc).__name__}) : reessayer"
        ) from exc
    if pair["quoteAsset"] != QUOTE:
        raise AssetRefusedError(
            f"{symbol} est cote en {pair['quoteAsset']} : seul l'{QUOTE} est gere"
        )
    if pair["status"] != "TRADING":
        raise AssetRefusedError(f"{symbol} n'est pas negociable en ce moment ({pair['status']})")
    return pair


def follow(session: Session, client: httpx.Client, symbol: str, name: str | None) -> bool:
    """Suit cet actif, nouveau ou deja suivi avant. Faux s'il l'est deja."""
    asset = find(session, symbol)
    if asset is not None and asset.is_active:
        return False
    pair = _listed_on_binance(client, symbol)
    if asset is None:
        base = pair["baseAsset"]
        asset = Asset(symbol=symbol, base=base, quote=QUOTE, name=name or base)
    asset.is_active = True
    asset.name = name or asset.name
    session.add(asset)
    audit.record(session, "asset_followed", None, symbol=symbol, cli=True)
    return True


def open_positions(session: Session, symbol: str) -> int:
    query = select(func.count()).select_from(Position)
    return session.exec(query.where(Position.symbol == symbol, Position.status == "open")).one()


def unfollow(session: Session, symbol: str, force: bool) -> None:
    """Arrete la collecte et les prix en direct. Les bougies et les positions restent."""
    asset = find(session, symbol)
    if asset is None or not asset.is_active:
        raise AssetRefusedError(f"{symbol} n'est pas suivi")
    count = open_positions(session, symbol)
    if count and not force:
        raise AssetRefusedError(
            f"{count} position(s) ouverte(s) sur {symbol} : sans prix en direct, leur stop ne se "
            "declenchera plus. Ajouter --forcer pour arreter quand meme"
        )
    asset.is_active = False
    session.add(asset)
    audit.record(session, "asset_unfollowed", None, symbol=symbol, cli=True)


def listing(session: Session) -> list[str]:
    """Une ligne par actif : symbole, etat, nom, derniere bougie."""
    last = dict(
        session.exec(select(Candle.symbol, func.max(Candle.ts)).group_by(Candle.symbol)).all()
    )
    return [
        f"{a.symbol:<12} {'suivi' if a.is_active else 'arrete':<7} {a.name:<16} "
        + (
            f"derniere bougie {last[a.symbol]:%Y-%m-%d %H:%M} UTC"
            if a.symbol in last
            else "aucune bougie"
        )
        for a in session.exec(select(Asset).order_by(col(Asset.symbol)))
    ]
