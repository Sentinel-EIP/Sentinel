"""Quand une position doit-elle se fermer toute seule ? (app.risk.exit, docs/API.md 5.4)"""

import pytest

from app.risk.check import PositionPlan, Side
from app.risk.exit import ExitReason, exit_reason

# Achat a 100, stop a 95, objectif a 110. La vente est son miroir.
LONG = PositionPlan(Side.LONG, 1, 100, stop_price=95, target_price=110)
SHORT = PositionPlan(Side.SHORT, 1, 100, stop_price=105, target_price=90)
STOP, TARGET = ExitReason.STOP_LOSS, ExitReason.TAKE_PROFIT


@pytest.mark.parametrize(
    ("position", "price", "expected"),
    [
        (LONG, 95.01, None),
        (LONG, 95, STOP),  # atteint des l'egalite
        (LONG, 80, STOP),  # le prix a saute par-dessus le stop
        (LONG, 109.99, None),
        (LONG, 110, TARGET),
        (LONG, 130, TARGET),
        (SHORT, 104.99, None),
        (SHORT, 105, STOP),
        (SHORT, 120, STOP),
        (SHORT, 90.01, None),
        (SHORT, 90, TARGET),
        (SHORT, 70, TARGET),
    ],
)
def test_stop_et_objectif(
    position: PositionPlan, price: float, expected: ExitReason | None
) -> None:
    assert exit_reason(position, price) is expected


@pytest.mark.parametrize("price", [1, 100, 10_000])
def test_sans_stop_ni_objectif_rien_ne_se_ferme(price: float) -> None:
    assert exit_reason(PositionPlan(Side.LONG, 1, 100), price) is None


@pytest.mark.parametrize(
    "position",
    [
        PositionPlan(Side.LONG, 1, 100, stop_price=105, target_price=90),
        PositionPlan(Side.SHORT, 1, 100, stop_price=95, target_price=110),
        PositionPlan(Side.LONG, 1, 100, stop_price=100, target_price=100),  # egaux a l'entree
    ],
)
@pytest.mark.parametrize("price", [80, 100, 120])
def test_un_niveau_du_mauvais_cote_est_ignore(position: PositionPlan, price: float) -> None:
    # Sinon la position se fermerait des l'ouverture.
    assert exit_reason(position, price) is None
