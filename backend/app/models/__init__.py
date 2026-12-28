"""Tables applicatives. Importer ce paquet enregistre toutes les tables dans
SQLModel.metadata (Alembic, tests)."""

from app.models.analysis import AiResult
from app.models.audit import AuditLog
from app.models.broker import (
    Mt5Account,
    Mt5Bridge,
    Mt5Closure,
    Mt5Order,
    Mt5Position,
    Mt5PositionChange,
)
from app.models.market import Asset, Candle
from app.models.portfolio import PaperAccount, Position, PositionChange, RiskCheck, RiskRule
from app.models.user import Invitation, PasswordReset, User, UserSession

__all__ = [
    "AiResult",
    "Asset",
    "AuditLog",
    "Candle",
    "Invitation",
    "Mt5Account",
    "Mt5Bridge",
    "Mt5Closure",
    "Mt5Order",
    "Mt5Position",
    "Mt5PositionChange",
    "PaperAccount",
    "PasswordReset",
    "Position",
    "PositionChange",
    "RiskCheck",
    "RiskRule",
    "User",
    "UserSession",
]
