"""Les phrases du gilet, montrees telles quelles au trader (docs/API.md, 5.3)."""

from app.risk.limits import EPSILON, LimitKind


def french_number(number: float, decimals: int = 2) -> str:
    # 1.6 -> "1,6" ; 1.0 -> "1" : l'ecriture francaise des messages. Pas de format « g » :
    # il ecrirait 912345000 en « 9,12345e+08 ».
    return f"{number:.{decimals}f}".rstrip("0").rstrip(".").replace(".", ",")


def apart(value: float, limit: float) -> str:
    """La valeur, avec assez de decimales pour ne pas s'ecrire comme la limite quand elle
    en differe : jamais « risque 1 %, votre limite est 1 % »."""
    for decimals in range(2, 7):
        text = french_number(value, decimals)
        if text != french_number(limit, decimals):
            break
    return text


_LIMITS = {
    LimitKind.RISK_PER_TRADE: "Cette position risque {value} % de votre capital, "
    "votre limite est {limit} %.",
    LimitKind.TOTAL_EXPOSURE: "Avec cette position, vos positions ouvertes valent {value} % de "
    "votre capital, votre limite est {limit} %.",
    LimitKind.DAILY_TRADES: "Vous avez pris {value} trades aujourd'hui, votre limite est {limit}.",
    LimitKind.DAILY_LOSS: "Votre perte du jour atteint {value} % de votre capital, "
    "votre limite est {limit} %.",
    LimitKind.WEEKLY_LOSS: "Votre perte de la semaine atteint {value} % de votre capital, "
    "votre limite est {limit} %.",
}

# La perte est repassee sous la limite apres l'avoir touchee : le dire, sinon le
# message semble faux.
_ALREADY_BLOCKED = {
    LimitKind.DAILY_LOSS: "Votre perte du jour a touche votre limite de {limit} %. Elle est "
    "maintenant de {value} %, mais le blocage tient jusqu'a minuit.",
    LimitKind.WEEKLY_LOSS: "Votre perte de la semaine a touche votre limite de {limit} %. Elle "
    "est maintenant de {value} %, mais le blocage tient jusqu'a la fin de la semaine.",
}

# Attendre ne suffira pas : la perte latente atteint la limite a elle seule.
COMES_BACK = {
    LimitKind.DAILY_LOSS: "Vos positions ouvertes suffisent a l'atteindre : demain aussi, "
    "si vous les gardez.",
    LimitKind.WEEKLY_LOSS: "Vos positions ouvertes suffisent a l'atteindre : la semaine "
    "prochaine aussi, si vous les gardez.",
}

# Sans cette phrase, le pourcentage semble faux a celui qui vient de declarer plus de capital.
BEFORE_RAISE = "Jusqu'a lundi, elle se calcule sur votre capital d'avant la hausse."

NO_STOP = "Vous avez choisi de toujours mettre un stop : cette position n'en a pas."
USELESS_STOP = (
    "Vous avez choisi de toujours mettre un stop : celui-ci est du mauvais cote du prix, "
    "il ne limite aucune perte."
)
STOP_TOUCHED = "Stop deja touche : il ne peut plus etre eloigne ni retire"


def limit_message(kind: LimitKind, value: float, limit: float) -> str:
    template = _LIMITS[kind]
    if kind in _ALREADY_BLOCKED and value < limit - EPSILON:
        template = _ALREADY_BLOCKED[kind]
    return template.format(value=apart(value, limit), limit=french_number(limit))


def already_reached(price: float) -> str:
    """Un nouveau stop ou objectif refuse : le mettre reviendrait a fermer la position."""
    now = french_number(price, 8)
    return f"Deja atteint au prix du moment ({now}) : la position se fermerait aussitot"
