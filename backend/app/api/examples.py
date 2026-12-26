"""Exemples du gilet dans la page de l'API (/docs) : le premier de chaque liste est
pre-rempli par Swagger, les autres sont dans le menu deroulant.

Sans eux, Swagger propose la plus petite valeur permise : 0,00000001 BTC, un capital
d'un centime. Les montants supposent un capital de 10 000 et tous les reglages par defaut."""

from typing import Any

from fastapi.openapi.models import Example

CAPITAL = 10_000


def _example(summary: str, **value: Any) -> Example:
    return Example(summary=summary, value=value)


# Sans stop, toute la position est en jeu. 0,001 BTC reste sous la limite de 1 % du
# capital (100) tant que le BTC vaut moins de 100 000 : cet exemple marche tel quel.
_SMALL: dict[str, Any] = {"symbol": "BTCUSDC", "side": "long", "quantity": 0.001}
_RISKY = _SMALL | {"quantity": 0.01}

ORDERS = {
    "petite": _example("Petite position, sans stop : acceptee", **_SMALL),
    "stop": _example(
        "Avec un stop et un objectif, a adapter au prix du moment",
        **_SMALL,
        stop_price=45_000,
        target_price=60_000,
    ),
    "risquee": _example("Trop de risque : avertissement", **_RISKY),
    "enorme": _example("Plus que le capital : bloquee", **_SMALL | {"quantity": 1}),
}

POSITIONS = ORDERS | {
    "confirmee": _example(
        "Trop de risque, avertissement accepte", **_RISKY, acknowledge_warnings=True
    ),
    "double_clic": _example(
        "Double clic : a envoyer deux fois, une seule position s'ouvre",
        **_SMALL,
        client_order_id="c7f1e2a4-0b6d-4a8e-9d55-3f2b1c9e7a10",
    ),
}

# Pour une position prise avec les exemples ci-dessus : des achats. Pas d'exemple avec null, qui
# retire un niveau : FastAPI enleve les null de cette page, il resterait une demande vide.
LEVELS = {
    "objectif": _example("Changer l'objectif", target_price=1_000_000),
    "stop": _example("Changer le stop, a adapter au prix du moment", stop_price=45_000),
    "eloigner": _example(
        "Eloigner beaucoup le stop, avertissement accepte",
        stop_price=10_000,
        acknowledge_warnings=True,
    ),
}

CLOSE = {"tout": _example("Toute la position : rien a envoyer")}

RULES = {
    "durcir": _example("Un pourcentage ou un nombre de trades", value=2, mode="block"),
    "exposition": _example("max_total_exposure_pct : de 10 en 10", value=50, mode="block"),
    "stop": _example("require_stop : 1 pour l'activer, 0 pour l'arreter", value=1, mode="block"),
}
