"""Configuration : valeurs de production verifiees au demarrage, secrets masques."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.db.session import engine


def settings(**values: Any) -> Settings:
    # _env_file=None : le test ne depend pas d'un .env present sur le poste.
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def test_valeurs_par_defaut_du_dev() -> None:
    s = settings()
    assert s.ENVIRONMENT == "local"
    assert s.is_local
    assert s.cookie_secure is False
    # Aucune origine de dev acceptee par defaut : docker-compose.dev.yml les ajoute.
    assert s.cors_origins == []
    assert s.allowed_origins == {"http://localhost:8080"}


@pytest.mark.parametrize(
    "app_url",
    [
        "http://sentinel.example.org",  # pas https
        "https://localhost",
        "https://127.0.0.1:8443",
        "http://localhost:8080",  # defaut de .env.example
    ],
)
def test_production_refuse_un_app_url_de_dev(app_url: str) -> None:
    with pytest.raises(ValidationError, match="ENVIRONMENT=production exige un APP_URL public"):
        settings(ENVIRONMENT="production", APP_URL=app_url)


def test_erreur_de_configuration_sans_les_secrets() -> None:
    with pytest.raises(ValidationError) as error:
        settings(ENVIRONMENT="production", API_SECRET_KEY="s3cr3t")
    assert "s3cr3t" not in str(error.value)


def test_production_avec_un_vrai_domaine() -> None:
    s = settings(ENVIRONMENT="production", APP_URL="https://sentinel.example.org")
    assert not s.is_local
    assert s.cookie_secure


def test_environnements_connus_seulement() -> None:
    with pytest.raises(ValidationError):
        settings(ENVIRONMENT="staging")


def test_secrets_masques_dans_les_journaux() -> None:
    s = settings(
        API_SECRET_KEY="cle-tres-secrete-" + "x" * 32,
        POSTGRES_PASSWORD="mdp/base@",
        REDIS_PASSWORD="mdp-redis",
        SMTP_PASSWORD="mdp-smtp",
    )
    for secret in ("cle-tres-secrete", "mdp/base@", "mdp-redis", "mdp-smtp"):
        assert secret not in repr(s)
        assert secret not in str(s.model_dump())
    # Les URL de connexion gardent le vrai mot de passe, echappe.
    assert ":mdp%2Fbase%40@" in s.database_url
    assert ":mdp-redis@" in s.redis_url


def test_erreurs_sql_sans_parametres() -> None:
    """Une erreur SQL journalisee ne contient pas les valeurs (emails, empreintes)."""
    assert engine.hide_parameters is True
