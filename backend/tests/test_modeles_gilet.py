"""Tables du gilet (#174, #211) : ce que la base garantit seule, meme si une route
oublie un controle. Sous SQLite et PostgreSQL (cles etrangeres actives dans les deux)."""

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, select

from app.models import PaperAccount, Position, RiskCheck, RiskRule, User

T0 = datetime(2026, 12, 19, 18, tzinfo=UTC)


def _user(session: Session, email: str = "alice@example.com") -> int:
    user = User(email=email, password_hash="h")
    session.add(user)
    session.commit()
    session.refresh(user)
    assert user.id is not None
    return user.id


def _position(user_id: int, **changes: object) -> Position:
    fields: dict[str, object] = {
        "user_id": user_id,
        "symbol": "BTCUSDC",
        "side": "long",
        "quantity": 0.05,
        "entry_price": 91_234.5,
        "stop_price": 88_000.0,
        "opened_at": T0,
    }
    fields.update(changes)
    return Position.model_validate(fields)


def _check(user_id: int, position_id: int | None) -> RiskCheck:
    return RiskCheck(
        user_id=user_id,
        position_id=position_id,
        symbol="BTCUSDC",
        side="long",
        quantity=0.05,
        entry_price=91_234.5,
        stop_price=88_000.0,
        decision="warn",
        amount_at_risk=161.7,
        risk_pct=1.6,
        violations=[{"kind": "max_risk_per_trade_pct", "mode": "warn", "limit": 1, "value": 1.6}],
        acknowledged_warnings=True,
    )


def test_un_trader_son_compte_ses_regles_ses_positions_son_journal(session: Session) -> None:
    uid = _user(session)
    session.add(PaperAccount(user_id=uid, capital=10_000))
    session.add(RiskRule(user_id=uid, kind="max_daily_loss_pct", value=2, mode="block"))
    position = _position(uid)
    session.add(position)
    session.commit()
    session.refresh(position)
    session.add(_check(uid, position.id))
    session.commit()

    assert session.get(PaperAccount, uid) is not None
    assert session.exec(select(PaperAccount.currency)).one() == "USDC"
    assert session.exec(select(Position)).one().mode == "simulation"
    assert session.exec(select(RiskCheck)).one().violations[0]["value"] == 1.6


def test_supprimer_un_compte_supprime_toutes_ses_donnees_du_gilet(session: Session) -> None:
    alice, bob = _user(session), _user(session, "bob@example.com")
    for uid in (alice, bob):
        session.add(PaperAccount(user_id=uid, capital=10_000))
        session.add(RiskRule(user_id=uid, kind="max_daily_trades", value=5, mode="block"))
        position = _position(uid)
        session.add(position)
        session.commit()
        session.refresh(position)
        session.add(_check(uid, position.id))
    session.commit()

    session.exec(delete(User).where(col(User.id) == alice))
    session.commit()

    for table in (PaperAccount, RiskRule, Position, RiskCheck):
        assert session.exec(select(table.user_id)).all() == [bob]  # type: ignore[attr-defined]


def test_supprimer_une_position_garde_son_controle_au_journal(session: Session) -> None:
    uid = _user(session)
    position = _position(uid)
    session.add(position)
    session.commit()
    session.refresh(position)
    session.add(_check(uid, position.id))
    session.commit()

    session.exec(delete(Position))
    session.commit()

    assert session.exec(select(RiskCheck.position_id)).all() == [None]


def test_une_position_ne_peut_appartenir_a_personne(session: Session) -> None:
    session.add(_position(user_id=999))
    with pytest.raises(IntegrityError):
        session.commit()


_REFUSED: dict[str, Callable[[int], object]] = {
    "capital nul": lambda uid: PaperAccount(user_id=uid, capital=0),
    "limite inconnue": lambda uid: RiskRule(user_id=uid, kind="max_leverage", value=1, mode="warn"),
    "mode inconnu": lambda uid: RiskRule(
        user_id=uid, kind="max_daily_trades", value=8, mode="ignore"
    ),
    "attente sans heure": lambda uid: RiskRule(
        user_id=uid,
        kind="max_daily_trades",
        value=8,
        mode="block",
        pending_value=10,
        pending_mode="block",
    ),
    "sens inconnu": lambda uid: _position(uid, side="buy"),
    "quantite nulle": lambda uid: _position(uid, quantity=0),
    "prix negatif": lambda uid: _position(uid, entry_price=-1),
    "mode inconnu de position": lambda uid: _position(uid, mode="paper"),
    "fermee sans prix de sortie": lambda uid: _position(uid, status="closed", closed_at=T0),
    "ouverte avec un prix de sortie": lambda uid: _position(uid, exit_price=90_000.0),
}


@pytest.mark.parametrize("case", list(_REFUSED))
def test_la_base_refuse_une_ligne_incoherente(session: Session, case: str) -> None:
    uid = _user(session)
    session.add(_REFUSED[case](uid))
    with pytest.raises(IntegrityError):
        session.commit()


def test_une_position_fermee_complete_est_acceptee(session: Session) -> None:
    uid = _user(session)
    session.add(_position(uid, status="closed", closed_at=T0, exit_price=90_000.0))
    session.commit()
    assert session.exec(select(Position.status)).one() == "closed"
