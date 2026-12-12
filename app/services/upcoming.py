"""Upcoming / incoming fixtures for the live board."""

from __future__ import annotations

import time
from datetime import timedelta

from app.config import Config
from app.services.api_football import ApiFootballClient, ApiFootballError
from app.services import fotmob
from app.timeutil import app_tz, format_dt, now as app_now, parse_api_datetime

_UPCOMING_CACHE: dict = {"at": 0.0, "items": [], "source": None}
_CACHE_TTL = 300  # seconds — fixtures list changes slowly

UPCOMING_STATUSES = {"NS", "TBD", "PST"}


def _kickoff_ts(kickoff) -> float:
    if not kickoff:
        return 0.0
    if kickoff.tzinfo is None:
        kickoff = kickoff.replace(tzinfo=app_tz())
    return kickoff.timestamp()


def _normalize_api_item(item: dict) -> dict | None:
    fixture = item.get("fixture") or {}
    league = item.get("league") or {}
    teams = item.get("teams") or {}
    status = (fixture.get("status") or {}).get("short") or "NS"
    if status not in UPCOMING_STATUSES:
        return None
    fixture_id = fixture.get("id")
    if not fixture_id:
        return None
    home = teams.get("home") or {}
    away = teams.get("away") or {}
    kickoff = parse_api_datetime(fixture.get("date"))
    return {
        "fixture_id": int(fixture_id),
        "status": status,
        "league": league.get("name") or "League",
        "country": league.get("country") or "",
        "home_name": home.get("name") or "Home",
        "away_name": away.get("name") or "Away",
        "home_logo": home.get("logo"),
        "away_logo": away.get("logo"),
        "kickoff_at": format_dt(kickoff, with_tz=True),
        "kickoff_ts": _kickoff_ts(kickoff),
        "source": "api-football",
    }


def _fetch_api_football(limit: int) -> list[dict]:
    client = ApiFootballClient()
    tz = Config.APP_TIMEZONE
    today = app_now().strftime("%Y-%m-%d")
    tomorrow = (app_now() + timedelta(days=1)).strftime("%Y-%m-%d")

    items: list[dict] = []
    seen: set[int] = set()

    for day in (today, tomorrow):
        try:
            for raw in client.fixtures_by_date(day, tz):
                row = _normalize_api_item(raw)
                if not row or row["fixture_id"] in seen:
                    continue
                # only future / not started
                if row["kickoff_ts"] and row["kickoff_ts"] < app_now().timestamp() - 60:
                    continue
                seen.add(row["fixture_id"])
                items.append(row)
        except ApiFootballError:
            continue

    if len(items) < 8:
        try:
            for raw in client.next_fixtures(max(limit, 20), tz):
                row = _normalize_api_item(raw)
                if not row or row["fixture_id"] in seen:
                    continue
                seen.add(row["fixture_id"])
                items.append(row)
        except ApiFootballError:
            pass

    items.sort(key=lambda r: (r.get("kickoff_ts") or 0, r["home_name"]))
    return items[:limit]


def _fetch_fotmob(limit: int) -> list[dict]:
    tz = Config.APP_TIMEZONE
    day = app_now().strftime("%Y%m%d")
    payload = fotmob._get("matches", {"date": day, "timezone": tz})
    items: list[dict] = []
    now_ts = app_now().timestamp()

    for league in payload.get("leagues") or []:
        league_name = league.get("name") or "League"
        country = league.get("ccode") or league.get("nation") or ""
        for match in league.get("matches") or []:
            status = match.get("status") or {}
            if status.get("ongoing") or status.get("finished"):
                continue
            utc = status.get("utcTime")
            kickoff = parse_api_datetime(utc)
            if kickoff and _kickoff_ts(kickoff) < now_ts - 60:
                continue
            home = match.get("home") or {}
            away = match.get("away") or {}
            fid = match.get("id")
            if not fid:
                continue
            items.append(
                {
                    "fixture_id": int(fid),
                    "status": "NS",
                    "league": league_name,
                    "country": country,
                    "home_name": home.get("name") or home.get("longName") or "Home",
                    "away_name": away.get("name") or away.get("longName") or "Away",
                    "home_logo": (
                        f"https://images.fotmob.com/image_resources/logo/teamlogo/"
                        f"{home.get('id')}_small.png"
                        if home.get("id")
                        else None
                    ),
                    "away_logo": (
                        f"https://images.fotmob.com/image_resources/logo/teamlogo/"
                        f"{away.get('id')}_small.png"
                        if away.get("id")
                        else None
                    ),
                    "kickoff_at": format_dt(kickoff, with_tz=True),
                    "kickoff_ts": _kickoff_ts(kickoff),
                    "source": "fotmob",
                }
            )

    items.sort(key=lambda r: (r.get("kickoff_ts") or 0, r["home_name"]))
    return items[:limit]


def get_upcoming_matches(limit: int = 36, force: bool = False) -> dict:
    limit = max(5, min(int(limit or 36), 60))
    now = time.time()
    if (
        not force
        and _UPCOMING_CACHE["items"]
        and (now - _UPCOMING_CACHE["at"]) < _CACHE_TTL
    ):
        items = _UPCOMING_CACHE["items"][:limit]
        return {
            "ok": True,
            "cached": True,
            "count": len(items),
            "matches": items,
            "source": _UPCOMING_CACHE.get("source"),
            "age_seconds": int(now - _UPCOMING_CACHE["at"]),
        }

    source = Config.data_source()
    if source in {"totalcorner", "db-only"}:
        from app.db import get_scrape_cache

        cached_items, updated_at = get_scrape_cache("totalcorner_upcoming")
        items = list(cached_items or [])
        _UPCOMING_CACHE["at"] = now
        _UPCOMING_CACHE["items"] = items
        _UPCOMING_CACHE["source"] = "totalcorner"
        return {
            "ok": True,
            "cached": True,
            "count": len(items[:limit]),
            "matches": items[:limit],
            "source": "totalcorner",
            "updated_at": str(updated_at) if updated_at else None,
            "age_seconds": 0,
        }

    items: list[dict] = []
    used = source
    try:
        if source == "api-football":
            items = _fetch_api_football(limit)
        elif source == "fotmob":
            items = _fetch_fotmob(limit)
        else:
            items = []
    except Exception:
        items = []

    if not items and source == "api-football":
        try:
            items = _fetch_fotmob(limit)
            used = "fotmob-fallback"
        except Exception:
            items = []

    _UPCOMING_CACHE["at"] = now
    _UPCOMING_CACHE["items"] = items
    _UPCOMING_CACHE["source"] = used
    return {
        "ok": True,
        "cached": False,
        "count": len(items[:limit]),
        "matches": items[:limit],
        "source": used,
        "age_seconds": 0,
    }
