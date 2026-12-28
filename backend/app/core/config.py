"""Configuration lue dans l'environnement (et .env) : tout ce qui change d'un
deploiement a l'autre (adresses, secrets, durees). Les constantes metier
(seuils, tailles d'historique, delais d'attente) restent pres du code qui les
utilise."""

from functools import lru_cache
from typing import Literal, Self
from urllib.parse import quote, urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Hotes qui ne designent que la machine elle-meme : jamais une adresse publique.
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}  # noqa: S104 - comparaison, pas d'ecoute


class Settings(BaseSettings):
    # hide_input_in_errors : une erreur de configuration (journalisee au
    # demarrage) ne recopie pas les valeurs recues, secrets compris.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    # local : poste de developpement et CI ; /docs et /openapi.json servis.
    # production : tout serveur (beta) ; /docs coupe, et APP_URL doit etre en
    # https sur un vrai domaine, sinon l'api, le worker, le scheduler et le feed
    # refusent de demarrer.
    ENVIRONMENT: Literal["local", "production"] = "local"
    LOG_LEVEL: str = "INFO"
    # Commit de l'image (argument de build GIT_SHA, docker-bake.hcl) : renvoye
    # par /health, et release des erreurs Sentry. "dev" hors image publiee.
    GIT_SHA: str = "dev"
    # Erreurs envoyees a Sentry (ou GlitchTip) : vide, rien n'est envoye.
    SENTRY_DSN: str = ""

    # Role APPLICATIF (la compose y met APP_DB_USER), jamais le superutilisateur.
    POSTGRES_USER: str = "sentinel_app"
    # Role applicatif : APP_DB_PASSWORD, exige par la compose.
    POSTGRES_PASSWORD: SecretStr = SecretStr("")
    POSTGRES_DB: str = "sentinel"
    POSTGRES_HOST: str = "db"
    POSTGRES_PORT: int = 5432

    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: SecretStr = SecretStr("")

    # Cle des empreintes HMAC des jetons (sessions, invitations, reinitialisations).
    # 32 caracteres minimum. La changer deconnecte tout le monde.
    API_SECRET_KEY: SecretStr = SecretStr("")
    # Adresse publique de l'application : liens des emails, et seule origine
    # (avec API_CORS_ORIGINS) acceptee pour une requete qui modifie quelque chose.
    # En https, le cookie de session porte l'option Secure.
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
    SMTP_PASSWORD: SecretStr = SecretStr("")
    SMTP_FROM: str = "Sentinel <no-reply@localhost>"
    SMTP_STARTTLS: bool = True
    # Autres origines acceptees (CORS et controle d'origine), separees par des
    # virgules. Vide en production : le front et l'API partagent APP_URL. En dev,
    # docker-compose.dev.yml y met Vite (5173) et Swagger (8000).
    API_CORS_ORIGINS: str = ""
    ML_SERVICE_URL: str = "http://ml:8100"

    # Donnees de marche : API publique de Binance, sans cle. data-api.binance.vision
    # ne sert que les donnees de marche, sans le blocage geographique (HTTP 451)
    # d'api.binance.com.
    BINANCE_BASE_URL: str = "https://data-api.binance.vision"
    # Actifs collectes : table `assets` (is_active), plus de liste en config.
    # Unites de temps collectees par le worker ; l'API la lit aussi (/alerts
    # refuse une unite non collectee) : meme valeur pour les deux services.
    MARKET_TIMEFRAMES: str = "1h,1d"
    MARKET_BACKFILL_DAYS: int = 90  # historique charge au premier passage

    # Prix en direct (service feed, app/feed). Fournisseur du flux : une cle de
    # app.feed.providers.PROVIDERS, egale a la colonne `source` des actifs qu'il
    # diffuse. Changer de source : ecrire un module, puis changer cette variable.
    FEED_PROVIDER: str = "binance"
    # Flux temps reel de Binance reserve aux donnees de marche (pendant de
    # data-api.binance.vision pour l'historique).
    BINANCE_STREAM_URL: str = "wss://data-stream.binance.vision"

    # Analyse du comportement (app/risk/behavior.py) : seuils ajustables pendant la
    # beta sans changer le code (#197). Une taille se compare a la taille habituelle
    # du trader ; a 1 ou moins, une position ordinaire declencherait une alerte.
    REVENGE_SIZE_RATIO: float = Field(default=2.0, gt=1, allow_inf_nan=False)
    REVENGE_WINDOW_MINUTES: int = Field(default=15, ge=1, le=1440)
    OVERSIZED_SIZE_RATIO: float = Field(default=2.0, gt=1, allow_inf_nan=False)

    # Ordres vers MetaTrader (docs/PONT-MT5.md). Coupe : le pont continue de lire le compte,
    # mais rien ne part. Comptes demo seulement, meme allume : aucun reglage n'ouvre le reel.
    MT5_ORDERS_ENABLED: bool = False

    @model_validator(mode="after")
    def _check_production(self) -> Self:
        """En production, un APP_URL de dev (http, localhost) est une erreur de
        .env : on refuse de demarrer plutot que de servir un cookie sans Secure
        et des liens d'invitation vers localhost."""
        if self.ENVIRONMENT == "production":
            url = urlsplit(self.APP_URL)
            if url.scheme != "https" or (url.hostname or "") in LOCAL_HOSTS:
                raise ValueError(
                    f"ENVIRONMENT=production exige un APP_URL public en https "
                    f"(ex. https://sentinel.example.org), pas {self.APP_URL!r}"
                )
        return self

    @property
    def is_local(self) -> bool:
        return self.ENVIRONMENT == "local"

    @field_validator("MARKET_TIMEFRAMES")
    @classmethod
    def _known_timeframes(cls, value: str) -> str:
        """Une unite inconnue est refusee au demarrage, pas a chaque collecte."""
        # Import differe : app.services.market importe lui-meme la configuration.
        from app.services.market import CANDLE_DURATIONS

        unknown = [t for t in _split(value) if t not in CANDLE_DURATIONS]
        if unknown:
            raise ValueError(
                f"unites de temps inconnues : {', '.join(unknown)}"
                f" (connues : {', '.join(CANDLE_DURATIONS)})"
            )
        return value

    @property
    def cookie_secure(self) -> bool:
        """Cookie de session en HTTPS seulement des que l'application l'est :
        deduit d'APP_URL, qu'un deploiement doit de toute facon renseigner."""
        return urlsplit(self.APP_URL).scheme == "https"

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
            f":{quote(self.POSTGRES_PASSWORD.get_secret_value(), safe='')}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def redis_url(self) -> str:
        password = self.REDIS_PASSWORD.get_secret_value()
        auth = f":{quote(password, safe='')}@" if password else ""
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
