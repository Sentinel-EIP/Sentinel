"""Mots de passe (argon2) et jetons aleatoires (sessions, invitations,
reinitialisations), stockes sous forme d'empreinte HMAC-SHA256."""

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

MIN_SECRET_LENGTH = 32
# Profil recommande par l'OWASP (19 Mio, 2 passes, 1 fil) plutot que celui
# d'argon2-cffi (64 Mio, 4 fils) : un login coute moins de memoire au serveur.
# Les parametres sont ecrits dans chaque hash : ceux faits avec l'ancien profil
# restent verifiables tels quels, et sont refaits a la connexion suivante.
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
# Hash d'un mot de passe jetable : verifie quand l'utilisateur n'existe pas,
# pour que la duree de reponse ne revele pas si un nom de compte existe.
_DUMMY_HASH = _hasher.hash("compte-inexistant")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Vrai si le hash a ete fait avec d'autres reglages que les actuels."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


def check_secret_key() -> None:
    """Appele au demarrage de l'API : une cle trop courte l'empeche de demarrer."""
    _secret()


def _secret() -> str:
    secret = get_settings().API_SECRET_KEY.get_secret_value()
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"API_SECRET_KEY doit faire au moins {MIN_SECRET_LENGTH} caracteres "
            "(openssl rand -hex 32)"
        )
    return secret


def new_token() -> str:
    """Jeton aleatoire de 256 bits, sur dans une URL et un cookie."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """Empreinte stockee en base a la place du jeton (64 caracteres hexa)."""
    return hmac.new(_secret().encode(), token.encode(), hashlib.sha256).hexdigest()
