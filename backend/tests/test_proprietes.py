"""Tests par proprietes (hypothesis) : des centaines de series generees, une regle
qui doit toujours tenir. Completent les exemples choisis a la main de test_market_risk
et test_market_quality (serie constante, prix tres grands, un seul prix...)."""

from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.models import Candle
from app.risk import metrics
from app.services.market import rejection_reason

# Prix realistes : strictement positifs et finis, du centime au milliard.
PRICE = st.floats(min_value=0.01, max_value=1e9, allow_nan=False, allow_infinity=False)
PRICES = st.lists(PRICE, min_size=1, max_size=200)
SCALE = st.floats(min_value=1e-3, max_value=1e3)


@given(PRICES)
def test_drawdowns_bornes(closes: list[float]) -> None:
    worst, current = metrics.drawdowns(closes)
    assert 0 <= current <= worst <= 1


@given(PRICES)
def test_volatilite_positive_ou_absente(closes: list[float]) -> None:
    vol = metrics.realized_volatility(closes, 8760)
    if len(closes) < 3:
        assert vol is None
    else:
        assert vol is not None
        assert vol >= 0


@given(PRICES, SCALE)
def test_independant_de_l_unite_de_prix(closes: list[float], k: float) -> None:
    # Meme serie en centimes ou en milliers d'euros : memes indicateurs.
    scaled = [k * c for c in closes]
    assert metrics.drawdowns(scaled) == pytest.approx(metrics.drawdowns(closes), abs=1e-9)
    vol, vol_scaled = (metrics.realized_volatility(s, 8760) for s in (closes, scaled))
    assert vol_scaled == (None if vol is None else pytest.approx(vol, rel=1e-6, abs=1e-6))


ANY_VALUE = st.floats(min_value=-1e9, max_value=1e9, allow_nan=False)


@given(ANY_VALUE, ANY_VALUE, ANY_VALUE, ANY_VALUE, ANY_VALUE)
def test_bougie_acceptee_coherente(o: float, h: float, low: float, c: float, v: float) -> None:
    candle = Candle(
        symbol="BTCEUR",
        timeframe="1h",
        ts=datetime(2026, 10, 1, tzinfo=UTC),
        open=o,
        high=h,
        low=low,
        close=c,
        volume=v,
    )
    # Ne leve jamais ; une bougie acceptee respecte toutes les regles.
    if rejection_reason(candle) is None:
        assert 0 < low <= min(o, c) <= max(o, c) <= h
        assert v >= 0
