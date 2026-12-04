"""Configuration centralisee. Aucune valeur en dur ailleurs dans le code."""

from functools import lru_cache
from typing import Literal
from urllib.parse import quote

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ENVIRONMENT: Literal["local", "shared-dev", "staging", "production"] = "local"
    LOG_LEVEL: str = "INFO"

    # Role APPLICATIF (la compose y met APP_DB_USER), jamais le superutilisateur.
    POSTGRES_USER: str = "sentinel_app"
    POSTGRES_PASSWORD: str = ""  # role applicatif : APP_DB_PASSWORD, exige par la compose
    POSTGRES_DB: str = "sentinel"
    POSTGRES_HOST: str = "db"
    POSTGRES_PORT: int = 5432

    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""

    # Cle des empreintes HMAC des jetons (sessions, invitations, reinitialisations).
    # 32 caracteres minimum. La changer deconnecte tout le monde.
    API_SECRET_KEY: str = ""
    # Adresse publique de l'application : liens des emails, et seule origine
    # (avec API_CORS_ORIGINS) acceptee pour une requete qui modifie quelque chose.
    APP_URL: str = "http://localhost:8080"
    SESSION_IDLE_DAYS: int = 7  # inactivite avant deconnexion
    SESSION_MAX_DAYS: int = 30  # duree maximale d'une session
    INVITATION_DAYS: int = 7
    PASSWORD_RESET_MINUTES: int = 60
    # Envoi des emails (SMTP standard, tout fournisseur). SMTP_HOST vide : aucun
    # email ; l'admin transmet lui-meme le lien d'invitation ou de reinitialisation.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "Sentinel <no-reply@localhost>"
    SMTP_STARTTLS: bool = True
    API_CORS_ORIGINS: str = "http://localhost:5173"
    ML_SERVICE_URL: str = "http://ml:8100"

    # Donnees de marche : API publique de Binance, sans cle. data-api.binance.vision
    # ne sert que les donnees de marche, sans le blocage geographique (HTTP 451)
    # d'api.binance.com.
    BINANCE_BASE_URL: str = "https://data-api.binance.vision"
    # Actifs collectes : table `assets` (is_active), plus de liste en config.
    MARKET_TIMEFRAMES: str = "1h,1d"
    MARKET_BACKFILL_DAYS: int = 90  # historique charge au premier passage

    # Prix en direct (service feed, app/feed). Fournisseur du flux : une cle de
    # app.feed.providers.PROVIDERS, egale a la colonne `source` des actifs qu'il
    # diffuse. Changer de source : ecrire un module, puis changer cette variable.
    FEED_PROVIDER: str = "binance"
    # Flux temps reel de Binance reserve aux donnees de marche (pendant de
    # data-api.binance.vision pour l'historique).
    BINANCE_STREAM_URL: str = "wss://data-stream.binance.vision"

    @property
    def cookie_secure(self) -> bool:
        """Cookie de session en HTTPS seulement, sauf en local (http://localhost)."""
        return self.ENVIRONMENT != "local"

    @property
    def session_cookie(self) -> str:
        """Nom du cookie de session. Hors local, le prefixe __Host- oblige le
        navigateur a refuser un cookie de ce nom pose par un autre sous-domaine
        (fixation de session) ; il exige Secure, d'ou le nom simple en local."""
        return "__Host-sentinel_session" if self.cookie_secure else "sentinel_session"

    @property
    def allowed_origins(self) -> set[str]:
        return {self.APP_URL.rstrip("/"), *self.cors_origins}

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg://{quote(self.POSTGRES_USER, safe='')}"
            f":{quote(self.POSTGRES_PASSWORD, safe='')}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def redis_url(self) -> str:
        auth = f":{quote(self.REDIS_PASSWORD, safe='')}@" if self.REDIS_PASSWORD else ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/0"

    @property
    def cors_origins(self) -> list[str]:
        return _split(self.API_CORS_ORIGINS)

    @property
    def market_timeframes(self) -> list[str]:
        return _split(self.MARKET_TIMEFRAMES)


def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
