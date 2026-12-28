"""Relier le nom d'un actif chez le courtier a celui de Sentinel (docs/PONT-MT5.md, 6)."""

import re
from collections.abc import Iterable

from app.models import Asset


def sentinel_symbol(broker_symbol: str, assets: Iterable[Asset]) -> str | None:
    """BTCUSD, BTCUSD.m, #BTCUSD, BTCUSDm ou BTCUSDT : le BTCUSDC de Sentinel, dont le dollar
    est la devise. None pour les autres : BTCEUR se cote dans une autre devise."""
    for asset in assets:
        name = rf"#?{re.escape(asset.base)}USD[A-Za-z]{{0,3}}([._#-].*)?"
        if re.fullmatch(name, broker_symbol, re.IGNORECASE):
            return asset.symbol
    return None
