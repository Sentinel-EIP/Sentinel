"""Tables du gilet (#174, #211) : ce que la base garantit seule, meme si une route
oublie un controle. Sous SQLite et PostgreSQL (cles etrangeres actives dans les deux)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, select

from app.models import PaperAccount, Position, PositionChange, RiskCheck, RiskRule, User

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


def _closed(user_id: int, **changes: object) -> Position:
    fields: dict[str, object] = {
        "status": "closed",
        "closed_at": T0 + timedelta(hours=1),
        "exit_price": 90_000.0,
        "close_reason": "manual",
    }
    fields.update(changes)
    return _position(user_id, **fields)


def _saved_position(session: Session, user_id: int) -> int:
    position = _position(user_id)
    session.add(position)
    session.commit()
    session.refresh(position)
    assert position.id is not None
    return position.id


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
        assert position.id is not None
        session.add(PositionChange(user_id=uid, position_id=position.id, new_stop_price=87_000))
    session.commit()

    session.exec(delete(User).where(col(User.id) == alice))
    session.commit()

    for table in (PaperAccount, RiskRule, Position, PositionChange, RiskCheck):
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
    "stop negatif": lambda uid: _position(uid, stop_price=-1),
    "objectif nul": lambda uid: _position(uid, target_price=0),
    "prix de sortie nul": lambda uid: _closed(uid, exit_price=0),
    "fermee sans prix de sortie": lambda uid: _closed(uid, exit_price=None),
    "fermee sans raison": lambda uid: _closed(uid, close_reason=None),
    "raison de fermeture inconnue": lambda uid: _closed(uid, close_reason="target"),
    "ouverte avec une raison de fermeture": lambda uid: _position(uid, close_reason="manual"),
    "fermee avant d'etre ouverte": lambda uid: _closed(uid, closed_at=T0 - timedelta(seconds=1)),
    "ouverte avec un prix de sortie": lambda uid: _position(uid, exit_price=90_000.0),
}


@pytest.mark.parametrize("case", list(_REFUSED))
def test_la_base_refuse_une_ligne_incoherente(session: Session, case: str) -> None:
    uid = _user(session)
    session.add(_REFUSED[case](uid))
    with pytest.raises(IntegrityError):
        session.commit()


@pytest.mark.parametrize("reason", ["stop_loss", "take_profit", "manual", "stop_out"])
def test_une_position_fermee_dit_pourquoi(session: Session, reason: str) -> None:
    """Les quatre raisons du contrat v0.2 de Sentinel-Lab, telles quelles."""
    uid = _user(session)
    session.add(_closed(uid, close_reason=reason))
    session.commit()
    assert session.exec(select(Position.close_reason)).one() == reason


@pytest.mark.parametrize("kind", ["max_weekly_loss_pct", "max_total_exposure_pct", "require_stop"])
def test_les_limites_prevues_par_197_ont_deja_leur_place(session: Session, kind: str) -> None:
    uid = _user(session)
    session.add(RiskRule(user_id=uid, kind=kind, value=1, mode="block"))
    session.commit()
    assert session.exec(select(RiskRule.kind)).one() == kind


def test_les_montants_sont_stockes_exactement(session: Session) -> None:
    # 8 decimales, la plus petite unite de BTC : lue comme elle a ete ecrite.
    uid = _user(session)
    session.add(_position(uid, quantity=0.12345678, entry_price=91_234.12345678))
    session.commit()
    session.expire_all()
    position = session.exec(select(Position)).one()
    assert (position.quantity, position.entry_price) == (0.12345678, 91_234.12345678)
    assert isinstance(position.quantity, float)


def test_modifier_une_regle_met_a_jour_son_heure(session: Session) -> None:
    uid = _user(session)
    session.add(RiskRule(user_id=uid, kind="max_daily_trades", value=8, mode="block"))
    session.commit()
    rule = session.exec(select(RiskRule)).one()
    before = rule.updated_at
    rule.value = 5
    session.commit()
    assert rule.updated_at > before


# --- Les modifications de stop et d'objectif ----------------------------------


def test_eloigner_son_stop_garde_l_ancienne_valeur(session: Session) -> None:
    uid = _user(session)
    pid = _saved_position(session, uid)
    session.add(
        PositionChange(user_id=uid, position_id=pid, old_stop_price=88_000, new_stop_price=85_000)
    )
    session.commit()
    change = session.exec(select(PositionChange)).one()
    assert (change.old_stop_price, change.new_stop_price) == (88_000, 85_000)


def test_supprimer_une_position_supprime_ses_modifications(session: Session) -> None:
    uid = _user(session)
    pid = _saved_position(session, uid)
    session.add(PositionChange(user_id=uid, position_id=pid, new_stop_price=87_000))
    session.commit()

    session.exec(delete(Position))
    session.commit()

    assert session.exec(select(PositionChange)).all() == []


def test_ajouter_ou_retirer_un_stop_est_une_modification(session: Session) -> None:
    uid = _user(session)
    pid = _saved_position(session, uid)
    session.add(PositionChange(user_id=uid, position_id=pid, new_stop_price=88_000))
    session.add(PositionChange(user_id=uid, position_id=pid, old_stop_price=88_000))
    session.commit()
    assert len(session.exec(select(PositionChange)).all()) == 2


@pytest.mark.parametrize(
    "prices",
    [
        {},
        {"old_stop_price": 88_000, "new_stop_price": 88_000},
        {"old_stop_price": 88_000, "new_stop_price": -1},
    ],
    ids=["rien", "meme stop", "stop negatif"],
)
def test_une_modification_vide_ou_fausse_est_refusee(
    session: Session, prices: dict[str, float]
) -> None:
    uid = _user(session)
    pid = _saved_position(session, uid)
    session.add(PositionChange.model_validate({"user_id": uid, "position_id": pid, **prices}))
    with pytest.raises(IntegrityError):
        session.commit()
