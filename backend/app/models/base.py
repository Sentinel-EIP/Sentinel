"""Dates : toujours en UTC, avec fuseau."""

from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(ts: datetime) -> datetime:
    """SQLite (tests) rend des dates naives : elles sont en UTC."""
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
