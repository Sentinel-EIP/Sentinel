"""Comparer un montant recu a un montant garde en base."""

from math import isclose


def same_amount(a: float | None, b: float | None) -> bool:
    """Le meme prix ou la meme quantite, a l'arrondi de la base pres.

    PostgreSQL garde 8 decimales, et 15 chiffres au plus d'un nombre recu de Python :
    123456789,12345679 y devient 123456789,123457. Comparer avec == verrait alors un
    changement qui n'existe pas. En dessous de 15 chiffres, deux montants differents a la
    8e decimale restent differents. None (pas de stop, par exemple) n'est egal qu'a None."""
    if a is None or b is None:
        return a is b
    return isclose(a, b, rel_tol=1e-14, abs_tol=6e-9)
