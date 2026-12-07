"""App timezone helpers — default Asia/Bangkok."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.config import Config


def app_tz() -> ZoneInfo:
    return ZoneInfo(Config.APP_TIMEZONE)


def now() -> datetime:
    """Aware datetime in app timezone."""
    return datetime.now(app_tz())


def now_naive() -> datetime:
    """Naive local wall-clock for MySQL DATETIME columns."""
    return now().replace(tzinfo=None)


def to_app_tz(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        # Treat naive DB values as already in app timezone
        return value.replace(tzinfo=app_tz())
    return value.astimezone(app_tz())


def parse_api_datetime(value: str | None) -> datetime | None:
    """Parse API ISO datetime (often UTC) into naive app-local DATETIME."""
    if not value:
        return None
    try:
        text = value.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(app_tz()).replace(tzinfo=None)
    except ValueError:
        return None


def format_dt(value: datetime | None, with_tz: bool = False) -> str | None:
    """Serialize for JSON/API — app-local wall clock."""
    if value is None:
        return None
    local = to_app_tz(value) if value.tzinfo else value
    text = local.strftime("%Y-%m-%d %H:%M:%S")
    if with_tz:
        # Explicit offset so frontend never guesses UTC
        offset = now().strftime("%z")  # +0700
        if len(offset) == 5:
            offset = f"{offset[:3]}:{offset[3:]}"
        return f"{text}{offset}"
    return text
