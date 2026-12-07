"""Daily request budget for API-Football.

Tracks process-local request counts and (when available) the provider's own
quota headers. Soft/hard remaining always prefer the provider numbers because
those are account-wide and survive process restarts.

Daily window follows API-Football: reset at 00:00 UTC.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from app.config import Config

_lock = threading.Lock()
_day_key = ""
_used = 0
_blocked = 0
_by_path: dict[str, int] = {}

# Last seen provider quota (account-wide, from response headers)
_provider: dict[str, Any] = {
    "limit": None,
    "remaining": None,
    "used": None,
    "minute_limit": None,
    "minute_remaining": None,
    "updated_at": None,
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _today_key() -> str:
    """API-Football daily quota resets at midnight UTC."""
    return _utc_now().strftime("%Y-%m-%d")


def _seconds_until_utc_reset() -> int:
    now = _utc_now()
    nxt = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(0, int((nxt - now).total_seconds()))


def _seconds_since_utc_midnight() -> int:
    now = _utc_now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((now - start).total_seconds()))


def _roll_if_needed(unlocked: bool = False) -> None:
    global _day_key, _used, _blocked, _by_path, _provider
    key = _today_key()
    if key == _day_key:
        return

    def _reset():
        global _day_key, _used, _blocked, _by_path, _provider
        _day_key = key
        _used = 0
        _blocked = 0
        _by_path = {}
        # Provider counters also roll at UTC midnight
        _provider = {
            "limit": _provider.get("limit"),
            "remaining": _provider.get("limit"),
            "used": 0 if _provider.get("limit") is not None else None,
            "minute_limit": None,
            "minute_remaining": None,
            "updated_at": None,
        }

    if unlocked:
        _reset()
        return
    with _lock:
        if key != _day_key:
            _reset()


def daily_limit() -> int:
    """Soft local cap from config (may be lower than plan max)."""
    return max(0, int(getattr(Config, "API_DAILY_BUDGET", 0) or 0))


def reserve() -> int:
    """Keep headroom for archive / forced sync / manual backfill."""
    return max(0, int(getattr(Config, "API_BUDGET_RESERVE", 0) or 0))


def used() -> int:
    _roll_if_needed()
    with _lock:
        return _used


def _header_int(headers: Mapping[str, Any], *names: str) -> int | None:
    for name in names:
        # requests.Response.headers is case-insensitive
        raw = headers.get(name)
        if raw is None:
            continue
        try:
            return int(str(raw).strip())
        except (TypeError, ValueError):
            continue
    return None


def ingest_provider_headers(headers: Mapping[str, Any] | None) -> None:
    """Read API-Football rate-limit headers after each HTTP call."""
    if not headers:
        return
    day_limit = _header_int(
        headers,
        "x-ratelimit-requests-limit",
        "X-Ratelimit-Requests-Limit",
    )
    day_remaining = _header_int(
        headers,
        "x-ratelimit-requests-remaining",
        "X-Ratelimit-Requests-Remaining",
    )
    minute_limit = _header_int(headers, "X-RateLimit-Limit", "x-ratelimit-limit")
    minute_remaining = _header_int(
        headers, "X-RateLimit-Remaining", "x-ratelimit-remaining"
    )
    if day_limit is None and day_remaining is None:
        return

    _roll_if_needed()
    with _lock:
        if day_limit is not None:
            _provider["limit"] = day_limit
        if day_remaining is not None:
            _provider["remaining"] = day_remaining
        lim = _provider.get("limit")
        rem = _provider.get("remaining")
        if lim is not None and rem is not None:
            _provider["used"] = max(0, int(lim) - int(rem))
        if minute_limit is not None:
            _provider["minute_limit"] = minute_limit
        if minute_remaining is not None:
            _provider["minute_remaining"] = minute_remaining
        _provider["updated_at"] = int(time.time())


def remaining(critical: bool = False) -> int | None:
    """Requests still allowed under soft/hard budget.

    Prefer provider remaining (account truth). When API_DAILY_BUDGET is set,
    also cap against provider-used so a process restart cannot reopen the
    soft budget.
    """
    soft_cap = daily_limit()
    _roll_if_needed()
    with _lock:
        provider_rem = _provider.get("remaining")
        provider_used = _provider.get("used")
        local_used = _used

    if provider_rem is not None:
        hard = max(0, int(provider_rem))
        if soft_cap > 0:
            # Soft cap vs account usage (not process-local after restart)
            used_for_cap = (
                int(provider_used)
                if provider_used is not None
                else local_used
            )
            hard = min(hard, max(0, soft_cap - used_for_cap))
        if critical:
            return hard
        return max(0, hard - reserve())

    if soft_cap <= 0:
        return None
    hard = max(0, soft_cap - local_used)
    if critical:
        return hard
    return max(0, hard - reserve())


def can_request(cost: int = 1, *, critical: bool = False) -> bool:
    left = remaining(critical=critical)
    if left is None:
        return True
    return left >= max(1, cost)


def record(path: str, cost: int = 1) -> int:
    global _used
    _roll_if_needed()
    path_key = (path or "?").split("?")[0]
    with _lock:
        _used += max(1, cost)
        _by_path[path_key] = _by_path.get(path_key, 0) + max(1, cost)
        return _used


def mark_blocked(path: str = "") -> None:
    global _blocked
    _roll_if_needed()
    with _lock:
        _blocked += 1
        if path:
            key = f"blocked:{path.split('?')[0]}"
            _by_path[key] = _by_path.get(key, 0) + 1


def snapshot() -> dict[str, Any]:
    soft_cap = daily_limit()
    _roll_if_needed()
    with _lock:
        local_used = _used
        blocked_n = _blocked
        by_path = dict(sorted(_by_path.items(), key=lambda kv: (-kv[1], kv[0])))
        day = _day_key
        provider = dict(_provider)

    path_total = sum(v for k, v in by_path.items() if not str(k).startswith("blocked:"))
    provider_limit = provider.get("limit")
    provider_remaining = provider.get("remaining")
    provider_used = provider.get("used")
    if (
        provider_used is None
        and provider_limit is not None
        and provider_remaining is not None
    ):
        provider_used = max(0, int(provider_limit) - int(provider_remaining))

    # Display: provider plan limit/used when known (matches dashboard.api-football.com)
    if provider_limit is not None and provider_remaining is not None:
        eff_limit = int(provider_limit)
        eff_used = int(provider_used or 0)
        provider_hard = max(0, int(provider_remaining))
    else:
        eff_limit = soft_cap or None
        eff_used = local_used
        provider_hard = None if soft_cap <= 0 else max(0, soft_cap - local_used)

    # Soft gate = provider hard ∩ local soft-cap headroom − reserve
    if provider_hard is None:
        hard_left = None
        soft_left = None
    else:
        hard_left = provider_hard
        gated = provider_hard
        if soft_cap > 0:
            gated = min(gated, max(0, soft_cap - eff_used))
        soft_left = max(0, gated - reserve())

    pct = None
    if eff_limit and eff_limit > 0:
        pct = round((eff_used / eff_limit) * 100, 1)
    soft_cap_pct = None
    if soft_cap > 0:
        soft_cap_pct = round((min(eff_used, soft_cap) / soft_cap) * 100, 1)

    # Pace / projection for the UTC day
    elapsed = _seconds_since_utc_midnight()
    per_hour = round((eff_used / elapsed) * 3600, 1) if eff_used else 0.0
    projected = int(round((eff_used / elapsed) * 86400)) if eff_used else 0
    reset_in = _seconds_until_utc_reset()

    # Soft local cap headroom (process counter vs API_DAILY_BUDGET)
    local_hard = None if soft_cap <= 0 else max(0, soft_cap - local_used)
    local_soft = None if local_hard is None else max(0, local_hard - reserve())

    return {
        "day": day,
        "day_tz": "UTC",
        "reset_in_seconds": reset_in,
        "used": eff_used,
        "limit": eff_limit,
        "reserve": reserve() if (eff_limit or soft_cap) else 0,
        "soft_remaining": soft_left,
        "hard_remaining": hard_left,
        "percent_used": pct,
        "soft_cap": soft_cap or None,
        "soft_cap_percent": soft_cap_pct,
        "blocked": blocked_n,
        "by_path": dict(list(by_path.items())[:16]),
        "path_total": path_total,
        "pace_per_hour": per_hour,
        "projected_eod": projected,
        "local": {
            "used": local_used,
            "limit": soft_cap or None,
            "hard_remaining": local_hard,
            "soft_remaining": local_soft,
            "path_total": path_total,
        },
        "provider": {
            "limit": provider_limit,
            "remaining": provider_remaining,
            "used": provider_used,
            "minute_limit": provider.get("minute_limit"),
            "minute_remaining": provider.get("minute_remaining"),
            "updated_at": provider.get("updated_at"),
            "source": "headers" if provider_remaining is not None else None,
        },
        "updated_at": int(time.time()),
    }
