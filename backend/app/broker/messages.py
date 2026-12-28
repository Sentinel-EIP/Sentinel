"""Messages echanges avec l'Expert Advisor (docs/PONT-MT5.md)."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.errors import ApiError

PROTOCOL_VERSION = 1
POLL_INTERVAL_MS = 1000


class BridgeIn(BaseModel):
    """Un message de l'EA. Un champ inconnu est refuse (422) : une faute de frappe dans
    « stop_price » compterait sinon une position comme sans stop, sans que personne le voie."""

    model_config = ConfigDict(extra="forbid")

    protocol_version: Literal[1]

    @model_validator(mode="before")
    @classmethod
    def _known_version(cls, data: Any) -> Any:
        """Avant les autres champs : un pont d'une autre version aurait sinon une 422, qui ne
        lui dit pas de se mettre a jour."""
        version = data.get("protocol_version") if isinstance(data, dict) else None
        if isinstance(version, int) and version != PROTOCOL_VERSION:
            raise ApiError(
                426,
                "upgrade_required",
                f"Version {version} du pont non prise en charge : mettez a jour Sentinel Bridge",
            )
        return data


class PairIn(BridgeIn):
    code: str = Field(min_length=1, max_length=32, examples=["K7QF-2M9X"])


class PairOut(BaseModel):
    token: str
    poll_interval_ms: int = POLL_INTERVAL_MS
