"""TotalCorner web scraper for https://www.totalcorner.com/match/today."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

from app.config import Config

TODAY_URL = "https://www.totalcorner.com/match/today"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_PAIR_RE = re.compile(r"(\d+)\s*-\s*(\d+)")
_ID_RE = re.compile(r"/(\d+)(?:[/?#]|$)")
_PAREN_RE = re.compile(r"^([^\(]+?)\s*\(([^)]+)\)\s*$")
_LEFT_PCT_RE = re.compile(r"left\s*:\s*([0-9.]+)\s*%", re.IGNORECASE)


class TotalCornerError(Exception):
    pass


def _parse_pair(text: str | None) -> tuple[int, int]:
    if not text:
        return 0, 0
    m = _PAIR_RE.search(text)
    if not m:
        return 0, 0
    return int(m.group(1)), int(m.group(2))


def _safe_int(text: str | None, default: int = 0) -> int:
    if not text:
        return default
    m = re.search(r"\d+", str(text))
    return int(m.group(0)) if m else default


def _extract_href_id(el) -> int | None:
    if not el:
        return None
    href = el.get("href") or ""
    m = _ID_RE.search(href)
    return int(m.group(1)) if m else None


def _clean_text(el) -> str:
    if not el:
        return ""
    return " ".join(el.stripped_strings)


def _parse_line_pair(raw: str) -> tuple[str | None, str | None]:
    """Parse '4.25 (5.75)' or '-2.25 ( -0.5)' or '+0.25' into (live_or_main, pre_or_alt)."""
    txt = re.sub(r"\s+", " ", (raw or "").strip())
    if not txt or txt in {"-", "—"}:
        return None, None
    # Handle pipe-separated like '2.75 | 1.25' (FT | 1H)
    if "|" in txt:
        parts = [p.strip() for p in txt.split("|") if p.strip()]
        first = parts[0] if parts else ""
        # Check if first part itself has parens like '2.75 (2.25)'
        m = _PAREN_RE.match(first)
        if m:
            return m.group(1).strip(), m.group(2).strip()
        return first or None, (parts[1] if len(parts) > 1 else None)
    m = _PAREN_RE.match(txt)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return txt, None


def _parse_status(raw_status: str) -> tuple[str, int]:
    s = (raw_status or "").strip()
    low = s.lower()
    if not s:
        return "NS", 0
    if low in {"half", "ht", "half time"}:
        return "HT", 45
    if low in {"full", "ft", "end", "ended", "fin"}:
        return "FT", 90
    if low in {"postp", "pst", "postponed", "canc", "cancelled", "abd"}:
        return "PST", 0
    m = re.match(r"^(\d+)(?:\+(\d+))?$", s)
    if m:
        minute = int(m.group(1))
        extra = int(m.group(2) or 0)
        total_min = minute + extra
        return ("1H" if minute <= 45 else "2H"), total_min
    return "1H", _safe_int(s, 0)


def _parse_kickoff_dt(time_str: str, tz_name: str) -> datetime | None:
    txt = (time_str or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", txt)
    if not m:
        return None
    tz = ZoneInfo(tz_name)
    now = datetime.now(tz)
    dt = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    # If kickoff looks > 12h in the past while still NS, it's likely tomorrow's early match
    if (now - dt).total_seconds() > 12 * 3600:
        dt = dt + timedelta(days=1)
    return dt


def _parse_timeline_events(tr) -> list[dict[str, Any]]:
    tl = tr.select_one("td.td_live .timeLine")
    if not tl:
        return []
    events: list[dict[str, Any]] = []
    for span in tl.select(".timeLineGoal"):
        style = span.get("style") or ""
        m = _LEFT_PCT_RE.search(style)
        if not m:
            continue
        pct = float(m.group(1))
        minute = max(1, min(95, round(pct * 0.9)))
        classes = " ".join(span.get("class") or [])
        if "home_corner_flag" in classes:
            events.append(
                {"minute": minute, "team_side": "home", "event_type": "Corner", "detail": "Corner", "player_name": None}
            )
            continue
        if "away_corner_flag" in classes:
            events.append(
                {"minute": minute, "team_side": "away", "event_type": "Corner", "detail": "Corner", "player_name": None}
            )
            continue
        img = span.select_one("img")
        src = (img.get("src") or "").lower() if img else ""
        if "home_goal" in src:
            events.append(
                {"minute": minute, "team_side": "home", "event_type": "Goal", "detail": "Goal", "player_name": None}
            )
        elif "away_goal" in src:
            events.append(
                {"minute": minute, "team_side": "away", "event_type": "Goal", "detail": "Goal", "player_name": None}
            )
    events.sort(key=lambda e: e["minute"])
    return events


def _build_odds_dict(ah_raw: str, ou_raw: str, crn_line_raw: str) -> dict[str, Any] | None:
    ah_main, ah_pre = _parse_line_pair(ah_raw)
    ou_main, ou_alt = _parse_line_pair(ou_raw)
    crn_main, crn_1h = _parse_line_pair(crn_line_raw)
    if not any([ah_main, ah_pre, ou_main, ou_alt, crn_main, crn_1h]):
        return None
    out: dict[str, Any] = {"bookmaker": "TotalCorner"}
    if ah_main or ah_pre:
        out["ah"] = {
            "line": ah_main or ah_pre,
            "pre": ah_pre,
        }
    if ou_main or ou_alt:
        out["ou"] = {
            "line": ou_main or ou_alt,
            "pre": ou_alt,
        }
    if crn_main or crn_1h:
        out["corner_line"] = {
            "line": crn_main or crn_1h,
            "half": crn_1h,
        }
    return out


def fetch_today_matches(timezone_name: str | None = None) -> dict[str, Any]:
    """Fetch and parse all live, upcoming, and finished matches from TotalCorner /match/today."""
    tz_name = timezone_name or Config.APP_TIMEZONE
    resp = requests.get(
        TODAY_URL,
        headers=HEADERS,
        cookies={"tz": tz_name},
        timeout=25,
    )
    if resp.status_code != 200:
        raise TotalCornerError(f"HTTP {resp.status_code} from TotalCorner")
    if "Just a moment..." in resp.text[:2000]:
        raise TotalCornerError("Blocked by Cloudflare challenge")

    soup = BeautifulSoup(resp.text, "html.parser")
    rows = soup.select("#inplay_match_table tr[data-match_id]")

    live: list[dict[str, Any]] = []
    upcoming: list[dict[str, Any]] = []
    finished: list[dict[str, Any]] = []
    odds_by_fixture: dict[int, dict[str, Any]] = {}

    for tr in rows:
        try:
            fixture_id = int(tr["data-match_id"])
        except (KeyError, TypeError, ValueError):
            continue

        league_id = _safe_int(tr.get("data-league_id"), 0) or None
        league_a = tr.select_one("td.td_league a")
        league_name = _clean_text(league_a) or "League"

        flag_img = tr.select_one("td.today-flag-cell img")
        flag_src = flag_img.get("src") if flag_img else None
        if flag_src and flag_src.startswith("//"):
            flag_src = "https:" + flag_src

        time_str = _clean_text(tr.select_one("td.today-match-time"))
        kickoff_dt = _parse_kickoff_dt(time_str, tz_name)

        status_raw = _clean_text(tr.select_one("td.match_status .match_status_minutes")) or _clean_text(
            tr.select_one("td.match_status")
        )
        status, elapsed = _parse_status(status_raw)

        home_td = tr.select_one("td.match_home")
        away_td = tr.select_one("td.match_away")
        home_a = home_td.select_one("a") if home_td else None
        away_a = away_td.select_one("a") if away_td else None
        home_name = _clean_text(home_a) or "Home"
        away_name = _clean_text(away_a) or "Away"
        home_id = _extract_href_id(home_a)
        away_id = _extract_href_id(away_a)

        yellow_home = _safe_int(_clean_text(home_td.select_one(".yellow_card")) if home_td else "", 0)
        yellow_away = _safe_int(_clean_text(away_td.select_one(".yellow_card")) if away_td else "", 0)
        red_home = _safe_int(_clean_text(home_td.select_one(".red_card")) if home_td else "", 0)
        red_away = _safe_int(_clean_text(away_td.select_one(".red_card")) if away_td else "", 0)

        home_goals, away_goals = _parse_pair(_clean_text(tr.select_one("td.match_goal")))

        corners_home, corners_away = _parse_pair(_clean_text(tr.select_one("td.match_corner .span_match_corner")))
        corners_1h_home, corners_1h_away = _parse_pair(_clean_text(tr.select_one("td.match_corner .span_half_corner")))

        dang_home, dang_away = _parse_pair(
            _clean_text(tr.select_one("td.match_attach .match_dangerous_attacks_div"))
        )
        dang_1h_home, dang_1h_away = _parse_pair(
            _clean_text(tr.select_one("td.match_attach .match_dangerous_attacks_half_div"))
        )

        ah_raw = _clean_text(tr.select_one("td.match_handicap"))
        ou_raw = _clean_text(tr.select_one("td.total_goals .match_total_goal_div")) or _clean_text(
            tr.select_one("td.total_goals")
        )
        crn_line_raw = _clean_text(tr.select_one("td.match_total_corner .match_total_corner_div")) or _clean_text(
            tr.select_one("td.match_total_corner")
        )
        odds = _build_odds_dict(ah_raw, ou_raw, crn_line_raw)
        if odds:
            odds_by_fixture[fixture_id] = odds

        events = _parse_timeline_events(tr) if status != "NS" else []

        item = {
            "fixture_id": fixture_id,
            "league_id": league_id,
            "league_name": league_name,
            "country": "",
            "league_logo": flag_src,
            "home_id": home_id,
            "away_id": away_id,
            "home_name": home_name,
            "away_name": away_name,
            "home_goals": home_goals,
            "away_goals": away_goals,
            "elapsed": elapsed,
            "status": status,
            "kickoff": kickoff_dt,
            "kickoff_time_str": time_str,
            "stats": {
                "home": {
                    "attacks": 0,
                    "dangerous_attacks": dang_home,
                    "shot_on": 0,
                    "shot_off": 0,
                    "corners": corners_home,
                    "possession": 0,
                    "yellow": yellow_home,
                    "red": red_home,
                },
                "away": {
                    "attacks": 0,
                    "dangerous_attacks": dang_away,
                    "shot_on": 0,
                    "shot_off": 0,
                    "corners": corners_away,
                    "possession": 0,
                    "yellow": yellow_away,
                    "red": red_away,
                },
                "extra": {
                    "dang_attacks_1h_home": dang_1h_home,
                    "dang_attacks_1h_away": dang_1h_away,
                    "corners_1h_home": corners_1h_home,
                    "corners_1h_away": corners_1h_away,
                },
            },
            "events": events,
            "odds": odds,
        }

        if status in {"1H", "HT", "2H", "ET", "BT", "P"}:
            live.append(item)
        elif status == "NS":
            upcoming.append(item)
        elif status in {"FT", "AET", "PEN"}:
            finished.append(item)

    return {
        "live": live,
        "upcoming": upcoming,
        "finished": finished,
        "odds_by_fixture": odds_by_fixture,
        "total_rows": len(rows),
    }
