"""FotMob public JSON API client (no key required).

Used as the default real-time data source.
Endpoints are unofficial but widely used for live scores + match stats.
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any

import requests

BASE = "https://www.fotmob.com/api/data"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Referer": "https://www.fotmob.com/",
}


class FotMobError(Exception):
    pass


def _get(path: str, params: dict | None = None) -> Any:
    url = f"{BASE}/{path.lstrip('/')}"
    resp = requests.get(url, headers=HEADERS, params=params or {}, timeout=25)
    if resp.status_code != 200:
        raise FotMobError(f"HTTP {resp.status_code}: {resp.text[:180]}")
    return resp.json()


def fetch_live_matches(timezone_name: str = "Asia/Bangkok") -> list[dict]:
    """Return ongoing matches for today (+ nearby) with basic info."""
    day = datetime.now(ZoneInfo(timezone_name)).strftime("%Y%m%d")
    payload = _get("matches", {"date": day, "timezone": timezone_name})
    live: list[dict] = []

    for league in payload.get("leagues") or []:
        league_name = league.get("name") or "League"
        country = league.get("ccode") or league.get("nation") or ""
        league_id = league.get("id") or league.get("primaryId")
        for match in league.get("matches") or []:
            status = match.get("status") or {}
            if not status.get("ongoing"):
                continue
            home = match.get("home") or {}
            away = match.get("away") or {}
            live.append(
                {
                    "fixture_id": match.get("id"),
                    "league_id": league_id,
                    "league_name": league_name,
                    "country": country,
                    "home_id": home.get("id"),
                    "away_id": away.get("id"),
                    "home_name": home.get("name") or home.get("longName") or "Home",
                    "away_name": away.get("name") or away.get("longName") or "Away",
                    "home_goals": _safe_int(home.get("score")),
                    "away_goals": _safe_int(away.get("score")),
                    "elapsed": parse_elapsed(status),
                    "status": normalize_status(status),
                    "kickoff": status.get("utcTime"),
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
                }
            )
    return live


def fetch_match_bundle(fixture_id: int) -> dict:
    """Fetch details + flattened stats + events for one match."""
    data = _get("matchDetails", {"matchId": fixture_id})
    header = data.get("header") or {}
    general = data.get("general") or {}
    content = data.get("content") or {}
    status = header.get("status") or {}
    teams = header.get("teams") or [{}, {}]
    home = teams[0] if len(teams) > 0 else {}
    away = teams[1] if len(teams) > 1 else {}

    stats_flat = flatten_stats(((content.get("stats") or {}).get("Periods") or {}).get("All"))
    events = extract_events(content.get("matchFacts") or {})

    return {
        "fixture_id": fixture_id,
        "league_id": general.get("leagueId"),
        "league_name": general.get("leagueName") or "League",
        "country": general.get("countryCode") or "",
        "home_id": home.get("id") or general.get("homeTeam", {}).get("id"),
        "away_id": away.get("id") or general.get("awayTeam", {}).get("id"),
        "home_name": home.get("name") or "Home",
        "away_name": away.get("name") or "Away",
        "home_goals": _safe_int(home.get("score")),
        "away_goals": _safe_int(away.get("score")),
        "elapsed": parse_elapsed(status),
        "status": normalize_status(status),
        "kickoff": status.get("utcTime") or general.get("matchTimeUTC"),
        "home_logo": home.get("imageUrl"),
        "away_logo": away.get("imageUrl"),
        "stats": map_soccer789_stats(stats_flat),
        "events": events,
        "raw_stats": stats_flat,
    }


def flatten_stats(period_block: dict | None) -> dict[str, list]:
    result: dict[str, list] = {}
    if not period_block:
        return result
    for group in period_block.get("stats") or []:
        for row in group.get("stats") or []:
            key = row.get("key")
            vals = row.get("stats")
            if not key or not isinstance(vals, list) or len(vals) < 2:
                continue
            if vals[0] is None and vals[1] is None:
                continue
            result[key] = vals
    return result


def map_soccer789_stats(flat: dict[str, list]) -> dict[str, dict[str, int]]:
    """Map FotMob stats into Soccer789-style attack/shot fields."""
    poss = _pair_int(flat.get("BallPossesion"), default=(50, 50))
    shot_on = _pair_int(flat.get("ShotsOnTarget"))
    shot_off = _pair_int(flat.get("ShotsOffTarget"))
    corners = _pair_int(flat.get("corners"))
    yellow = _pair_int(flat.get("yellow_cards"))
    red = _pair_int(flat.get("red_cards"))
    touches = _pair_int(flat.get("touches_opp_box"))
    big_chance = _pair_int(flat.get("big_chance"))
    shots_in_box = _pair_int(flat.get("shots_inside_box"))
    opp_half = _pair_int(flat.get("opposition_half_passes"))
    total_shots = _pair_int(flat.get("total_shots"))

    # Dangerous attacks ≈ pressure in box (closest public proxy)
    dang_home = touches[0] + big_chance[0] + shots_in_box[0]
    dang_away = touches[1] + big_chance[1] + shots_in_box[1]
    if dang_home == 0 and dang_away == 0:
        dang_home = shot_on[0] * 2 + shot_off[0] + corners[0]
        dang_away = shot_on[1] * 2 + shot_off[1] + corners[1]

    # Attacks ≈ broader territorial pressure
    att_home = max(opp_half[0] // 3, dang_home + total_shots[0] + corners[0])
    att_away = max(opp_half[1] // 3, dang_away + total_shots[1] + corners[1])

    return {
        "home": {
            "attacks": att_home,
            "dangerous_attacks": dang_home,
            "shot_on": shot_on[0],
            "shot_off": shot_off[0],
            "corners": corners[0],
            "possession": poss[0],
            "yellow": yellow[0],
            "red": red[0],
        },
        "away": {
            "attacks": att_away,
            "dangerous_attacks": dang_away,
            "shot_on": shot_on[1],
            "shot_off": shot_off[1],
            "corners": corners[1],
            "possession": poss[1],
            "yellow": yellow[1],
            "red": red[1],
        },
    }


def extract_events(match_facts: dict) -> list[dict]:
    events = []
    raw = match_facts.get("events")
    if isinstance(raw, dict):
        candidates = raw.get("events") or []
    elif isinstance(raw, list):
        candidates = raw
    else:
        candidates = []

    for key in ("highlights", "keyEvents", "eventsList"):
        block = match_facts.get(key)
        if isinstance(block, list):
            candidates = list(candidates) + block

    for item in candidates:
        if not isinstance(item, dict):
            continue
        etype = str(item.get("type") or item.get("eventType") or "")
        lower = etype.lower()
        if not any(k in lower for k in ("goal", "card", "yellow", "red")):
            continue
        side = "home" if item.get("isHome") else "away"
        events.append(
            {
                "minute": _safe_int(item.get("time") or item.get("minutesLogged")),
                "team_side": side,
                "event_type": etype or "Event",
                "detail": item.get("name") or item.get("card") or "",
                "player_name": item.get("player", {}).get("name")
                if isinstance(item.get("player"), dict)
                else item.get("playerName") or item.get("name"),
            }
        )
    return events


def parse_elapsed(status: dict) -> int:
    live = status.get("liveTime") or {}
    short = str(live.get("short") or "")
    long = str(live.get("long") or "")
    if "HT" in short.upper() or "half" in str(live.get("longKey") or "").lower():
        return 45
    # strip unicode markers like 44‎'‎
    cleaned = re.sub(r"[^\d:]", "", short) or re.sub(r"[^\d:]", "", long)
    if ":" in cleaned:
        mins = cleaned.split(":", 1)[0]
        return _safe_int(mins)
    if cleaned:
        return _safe_int(cleaned)
    # infer from halfs timestamps if needed
    return _safe_int(live.get("maxTime")) or (90 if status.get("finished") else 0)


def normalize_status(status: dict) -> str:
    if status.get("finished"):
        return "FT"
    live = status.get("liveTime") or {}
    short = str(live.get("short") or "").upper()
    if "HT" in short:
        return "HT"
    if status.get("ongoing"):
        elapsed = parse_elapsed(status)
        return "2H" if elapsed > 45 else "1H"
    if status.get("started"):
        return "LIVE"
    return "NS"


def _pair_int(values: list | None, default: tuple[int, int] = (0, 0)) -> tuple[int, int]:
    if not values or len(values) < 2:
        return default
    return _safe_int(values[0]), _safe_int(values[1])


def _safe_int(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value)
    m = re.search(r"-?\d+", text)
    return int(m.group()) if m else 0
