"""Analyse du comportement : les regles (#337, docs/API.md 5.7).

Taille habituelle de 100 partout, sauf mention contraire. Chaque seuil est teste
juste en dessous, exactement dessus et juste au-dessus."""

from datetime import UTC, datetime, timedelta

import pytest

from app.risk.behavior import (
    BehaviorAlert,
    BehaviorKind,
    BehaviorThresholds,
    LosingTrade,
    Severity,
    Trade,
    overtrading_alert,
    size_alerts,
    usual_size,
)
from app.risk.limits import Mode, Rule

NOW = datetime(2026, 12, 19, 18, 0, tzinfo=UTC)
SINCE = NOW - timedelta(days=7)


def usual(count: int = 5, size: float = 100) -> list[Trade]:
    """Des trades ordinaires, un par heure, finis bien avant NOW."""
    return [Trade(i, NOW - timedelta(hours=count + 1 - i), size) for i in range(1, count + 1)]


def judge(
    size: float, *losses: LosingTrade, before: list[Trade] | None = None
) -> BehaviorAlert | None:
    """L'alerte de la position 99, prise a NOW, apres ces trades et ces pertes."""
    trades = [*(usual() if before is None else before), Trade(99, NOW, size)]
    alerts = size_alerts(trades, losses, SINCE, BehaviorThresholds())
    assert len(alerts) <= 1
    return alerts[0] if alerts else None


def loss(minutes_before: float, position_id: int = 5) -> LosingTrade:
    return LosingTrade(position_id, NOW - timedelta(minutes=minutes_before))


# --- La taille habituelle -----------------------------------------------------


def test_la_taille_habituelle_est_une_mediane() -> None:
    # Un seul enorme trade ne change pas l'habitude ; une moyenne donnerait 2 080.
    trades = [*usual(4), Trade(5, NOW, 10_000)]
    assert usual_size(trades) == 100


@pytest.mark.parametrize(("count", "known"), [(0, False), (4, False), (5, True)])
def test_il_faut_cinq_trades_pour_connaitre_l_habitude(count: int, known: bool) -> None:
    assert (usual_size(usual(count)) is not None) is known


def test_seuls_les_vingt_derniers_trades_comptent() -> None:
    # Il a trade 1 000 pendant longtemps, puis 100 sur ses 20 derniers trades.
    old = [Trade(-i, NOW - timedelta(days=5, hours=i), 1_000) for i in range(50, 0, -1)]
    assert usual_size([*old, *usual(20)]) == 100


def test_le_vingt_et_unieme_trade_ne_compte_plus() -> None:
    # 10 trades a 100 et 10 a 300 : 200. Un trade de plus, plus ancien, ferait 300.
    twenty = [*usual(10, size=100), *usual(10, size=300)]
    assert usual_size([Trade(0, NOW - timedelta(days=1), 300), *twenty]) == 200


# --- Position trop grosse -----------------------------------------------------


@pytest.mark.parametrize(("size", "alerted"), [(199.9, False), (200, True), (200.1, True)])
def test_trop_grosse_a_partir_de_deux_fois_l_habitude(size: float, alerted: bool) -> None:
    alert = judge(size)
    assert (alert is not None) is alerted
    if alert:
        assert (alert.kind, alert.severity) == (BehaviorKind.OVERSIZED_POSITION, Severity.WARNING)
        assert (alert.position_ids, alert.at) == ((99,), NOW)


def test_le_seuil_exact_ne_se_perd_pas_dans_les_arrondis() -> None:
    # 0.1 + 0.2 = 0.30000000000000004 : le ratio vaut 1.9999999999999998.
    assert judge(0.6, before=usual(size=0.1 + 0.2)) is not None


def test_une_grosse_position_ne_releve_pas_sa_propre_reference() -> None:
    alert = judge(300, before=usual(5))
    assert alert is not None
    assert alert.evidence == {"size_ratio": 3}


def test_pas_d_alerte_de_taille_sans_habitude_connue() -> None:
    assert judge(10_000, loss(1), before=usual(4)) is None


def test_les_trades_plus_vieux_que_la_periode_servent_de_reference_sans_etre_juges() -> None:
    before = [*usual(5), Trade(6, NOW - timedelta(minutes=40), 500)]
    alerts = size_alerts(
        [*before, Trade(99, NOW, 500)], [], NOW - timedelta(minutes=30), BehaviorThresholds()
    )
    assert [a.position_ids for a in alerts] == [(99,)]


# --- Trading de revanche ------------------------------------------------------


@pytest.mark.parametrize(
    ("minutes", "kind"),
    [
        (0, BehaviorKind.REVENGE_TRADING),
        (14.99, BehaviorKind.REVENGE_TRADING),
        (15, BehaviorKind.REVENGE_TRADING),
        (15.01, BehaviorKind.OVERSIZED_POSITION),
    ],
)
def test_revanche_dans_les_quinze_minutes_apres_une_perte(
    minutes: float, kind: BehaviorKind
) -> None:
    alert = judge(200, loss(minutes))
    assert alert is not None
    assert alert.kind is kind


def test_revanche_montre_la_perte_puis_la_position_et_ses_chiffres() -> None:
    alert = judge(250, loss(4, position_id=5))
    assert alert is not None
    assert alert.position_ids == (5, 99)
    assert alert.evidence == {"size_ratio": 2.5, "minutes_after_loss": 4}
    assert alert.severity is Severity.WARNING
    assert alert.message == (
        "Position de 2,5 fois votre taille habituelle, 4 minutes apres une perte."
    )


@pytest.mark.parametrize(
    ("minutes", "text"), [(0.5, "moins d'une minute apres"), (1.9, ", 1 minute apres")]
)
def test_le_delai_se_lit_en_francais(minutes: float, text: str) -> None:
    alert = judge(200, loss(minutes))
    assert alert is not None
    assert text in alert.message


def test_une_position_de_taille_normale_apres_une_perte_n_est_pas_une_revanche() -> None:
    assert judge(199, loss(1)) is None


def test_une_perte_arrivee_apres_l_ouverture_ne_compte_pas() -> None:
    alert = judge(200, loss(-1))
    assert alert is not None
    assert alert.kind is BehaviorKind.OVERSIZED_POSITION


def test_plusieurs_pertes_la_plus_recente_est_montree() -> None:
    alert = judge(200, loss(3, 4), loss(10, 3), loss(20, 2))
    assert alert is not None
    assert alert.position_ids == (4, 99)


def test_les_seuils_sont_des_parametres() -> None:
    limits = BehaviorThresholds(
        revenge_size_ratio=3, revenge_window=timedelta(minutes=5), oversized_size_ratio=4
    )
    trades = [*usual(), Trade(99, NOW, 300)]
    assert size_alerts(trades, [loss(6)], SINCE, limits) == []
    [alert] = size_alerts(trades, [loss(5)], SINCE, limits)
    assert alert.kind is BehaviorKind.REVENGE_TRADING


# --- Surtrading ---------------------------------------------------------------


@pytest.mark.parametrize(("count", "alerted"), [(0, False), (7, False), (8, True), (9, True)])
def test_surtrading_quand_la_limite_du_jour_est_atteinte(count: int, alerted: bool) -> None:
    today = usual(count)
    alert = overtrading_alert(today, Rule(8, Mode.BLOCK))
    assert (alert is not None) is alerted
    if alert:
        assert alert.kind is BehaviorKind.OVERTRADING
        assert alert.at == today[7].opened_at  # le trade qui a atteint la limite
        assert alert.position_ids == tuple(t.position_id for t in today)
        assert alert.evidence == {"trades": count, "limit": 8}


@pytest.mark.parametrize(
    ("mode", "severity"), [(Mode.BLOCK, Severity.CRITICAL), (Mode.WARN, Severity.WARNING)]
)
def test_rouge_seulement_si_la_limite_bloque(mode: Mode, severity: Severity) -> None:
    alert = overtrading_alert(usual(8), Rule(8, mode))
    assert alert is not None
    assert alert.severity is severity
