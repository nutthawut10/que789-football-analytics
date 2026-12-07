"""API-Football client (api-sports.io).

Free plan: 100 requests/day — enough for demos with caching.
Cheapest paid: Pro ~$19/month — 7,500 requests/day.
Docs: https://www.api-football.com/documentation-v3

All HTTP calls go through a daily budget gate (`api_budget`) so background
sync cannot burn the whole quota.
"""

from __future__ import annotations

from typing import Any

import requests

from app.config import Config
from app.services import api_budget

STAT_ALIASES = {
    "attacks": {"attacks", "attack"},
    "dangerous_attacks": {"dangerous attacks", "dangerous attack"},
    "shot_on": {"shots on goal", "shots on target", "shot on target"},
    "shot_off": {"shots off goal", "shots off target", "shot off target"},
    "corners": {"corner kicks", "corners"},
    "possession": {"ball possession", "possession"},
    "yellow": {"yellow cards", "yellow card"},
    "red": {"red cards", "red card"},
}


class ApiFootballError(Exception):
    pass


class ApiFootballBudgetError(ApiFootballError):
    """Raised when the local daily request budget is exhausted."""


class ApiFootballClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        self.api_key = api_key or Config.API_FOOTBALL_KEY
        self.base_url = (base_url or Config.API_FOOTBALL_BASE).rstrip("/")
        if not self.api_key:
            raise ApiFootballError("API_FOOTBALL_KEY is empty")

    def _get(
        self,
        path: str,
        params: dict | None = None,
        *,
        critical: bool = False,
    ) -> dict[str, Any]:
        if not api_budget.can_request(1, critical=critical):
            api_budget.mark_blocked(path)
            snap = api_budget.snapshot()
            raise ApiFootballBudgetError(
                f"API daily budget exhausted ({snap['used']}/{snap['limit']})"
            )

        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = {
            "x-apisports-key": self.api_key,
            "Accept": "application/json",
        }
        resp = requests.get(url, headers=headers, params=params or {}, timeout=25)
        # Count locally + sync account quota from provider headers
        api_budget.record(path)
        try:
            api_budget.ingest_provider_headers(resp.headers)
        except Exception:
            pass
        if resp.status_code == 429:
            raise ApiFootballError(f"HTTP 429 rate limited: {resp.text[:200]}")
        if resp.status_code != 200:
            raise ApiFootballError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        errors = data.get("errors")
        if errors:
            raise ApiFootballError(str(errors))
        return data

    def live_fixtures(self, league_ids: str | None = None) -> list[dict]:
        params = {"live": league_ids or "all"}
        # Keep scoreboard alive even when soft budget is low.
        data = self._get("/fixtures", params, critical=True)
        return data.get("response", [])

    def fixtures_by_date(self, date: str, timezone_name: str = "Asia/Bangkok") -> list[dict]:
        data = self._get(
            "/fixtures",
            {"date": date, "timezone": timezone_name},
        )
        return data.get("response", [])

    def next_fixtures(self, count: int = 30, timezone_name: str = "Asia/Bangkok") -> list[dict]:
        data = self._get(
            "/fixtures",
            {"next": max(1, min(int(count), 50)), "timezone": timezone_name},
        )
        return data.get("response", [])

    def fixture_statistics(self, fixture_id: int, *, critical: bool = False) -> list[dict]:
        data = self._get(
            "/fixtures/statistics",
            {"fixture": fixture_id},
            critical=critical,
        )
        return data.get("response", [])

    def fixture_events(self, fixture_id: int, *, critical: bool = False) -> list[dict]:
        data = self._get(
            "/fixtures/events",
            {"fixture": fixture_id},
            critical=critical,
        )
        return data.get("response", [])

    def odds_prematch(
        self,
        *,
        fixture_id: int | None = None,
        date: str | None = None,
        bookmaker: int | None = None,
        bet: int | None = None,
        page: int = 1,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"page": max(1, int(page))}
        if fixture_id is not None:
            params["fixture"] = int(fixture_id)
        if date:
            params["date"] = date
        if bookmaker is not None:
            params["bookmaker"] = int(bookmaker)
        if bet is not None:
            params["bet"] = int(bet)
        return self._get("/odds", params)

    def odds_live(
        self,
        *,
        fixture_id: int | None = None,
        bet: int | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if fixture_id is not None:
            params["fixture"] = int(fixture_id)
        if bet is not None:
            params["bet"] = int(bet)
        return self._get("/odds/live", params)


def _norm(text: str) -> str:
    return (text or "").strip().lower()


def _parse_int(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).replace("%", "").strip()
    if not text or text in {"null", "None", "-"}:
        return 0
    try:
        return int(float(text))
    except ValueError:
        return 0


EMPTY_STATS = {
    "home": {
        "attacks": 0,
        "dangerous_attacks": 0,
        "shot_on": 0,
        "shot_off": 0,
        "corners": 0,
        "possession": 50,
        "yellow": 0,
        "red": 0,
    },
    "away": {
        "attacks": 0,
        "dangerous_attacks": 0,
        "shot_on": 0,
        "shot_off": 0,
        "corners": 0,
        "possession": 50,
        "yellow": 0,
        "red": 0,
    },
}


def empty_stats() -> dict[str, dict[str, int]]:
    return {
        "home": dict(EMPTY_STATS["home"]),
        "away": dict(EMPTY_STATS["away"]),
    }


def stats_have_signal(stats: dict | None) -> bool:
    """True only when there is real pressure signal — not empty / default rows.

    Possession 0 or 50 alone must NOT count: API often returns null→0 for
    lower leagues with no statistics, which previously poisoned whole charts.
    """
    if not stats:
        return False
    for side in ("home", "away"):
        s = stats.get(side) or {}
        if any(
            int(s.get(k) or 0)
            for k in (
                "attacks",
                "dangerous_attacks",
                "shot_on",
                "shot_off",
                "corners",
            )
        ):
            return True
        poss = int(s.get("possession") or 50)
        # Meaningful split only (ignore 0 / 50 defaults)
        if 1 <= poss <= 99 and poss != 50:
            return True
    return False


def parse_events(events_response: list[dict], home_name: str, away_name: str) -> list[dict]:
    """Normalize API-Football events for DB + chart synthesis."""
    home_l = (home_name or "").lower()
    away_l = (away_name or "").lower()
    out = []
    for ev in events_response or []:
        team_name = ((ev.get("team") or {}).get("name") or "").lower()
        if home_l and home_l in team_name:
            side = "home"
        elif away_l and away_l in team_name:
            side = "away"
        elif team_name and home_l and team_name[:4] == home_l[:4]:
            side = "home"
        else:
            side = "away" if team_name else "home"
        minute = _parse_int((ev.get("time") or {}).get("elapsed"))
        etype = ev.get("type") or "Event"
        detail = ev.get("detail") or ""
        player = ((ev.get("player") or {}).get("name")) or ""
        out.append(
            {
                "minute": minute,
                "team_side": side,
                "event_type": str(etype)[:40],
                "detail": str(detail)[:120],
                "player_name": str(player)[:120],
            }
        )
    return out


def synthesize_snapshots_from_events(
    events: list[dict],
    elapsed: int,
    goals: tuple[int, int],
) -> list[dict]:
    """Build minute snapshots when official statistics are unavailable.

    Uses goals/cards as pressure proxies so charts are not blank.
    """
    elapsed = max(0, int(elapsed or 0))
    by_min: dict[int, list[dict]] = {}
    for ev in events:
        by_min.setdefault(int(ev.get("minute") or 0), []).append(ev)

    h = empty_stats()["home"]
    a = empty_stats()["away"]
    home_g = away_g = 0
    snaps = []
    for minute in range(0, elapsed + 1):
        if minute > 0 and minute % 5 == 0:
            h["attacks"] += 1
            a["attacks"] += 1
        for ev in by_min.get(minute, []):
            side = h if ev.get("team_side") == "home" else a
            et = (ev.get("event_type") or "").lower()
            detail = (ev.get("detail") or "").lower()
            if et == "goal" or "goal" in detail:
                side["shot_on"] += 1
                side["dangerous_attacks"] += 4
                side["attacks"] += 5
                if ev.get("team_side") == "home":
                    home_g += 1
                else:
                    away_g += 1
            elif et == "card":
                if "red" in detail:
                    side["red"] += 1
                else:
                    side["yellow"] += 1
                side["attacks"] += 1
            elif et == "subst":
                side["attacks"] += 1

        total = h["dangerous_attacks"] + a["dangerous_attacks"]
        if total:
            h["possession"] = max(35, min(65, round(100 * h["dangerous_attacks"] / total)))
            a["possession"] = 100 - h["possession"]

        snaps.append(
            {
                "minute": minute,
                "home_goals": home_g,
                "away_goals": away_g,
                "stats": {"home": dict(h), "away": dict(a)},
            }
        )
    if snaps:
        snaps[-1]["home_goals"], snaps[-1]["away_goals"] = goals
    return snaps


def extract_team_stats(
    statistics_response: list[dict],
    *,
    home_id: int | None = None,
    away_id: int | None = None,
    home_name: str | None = None,
    away_name: str | None = None,
) -> dict[str, dict[str, int]]:
    """Convert API-Football statistics payload into home/away numeric dicts."""
    result = empty_stats()

    if not statistics_response:
        return result

    def _side_for(block: dict) -> str | None:
        team = block.get("team") or {}
        tid = team.get("id")
        name = (team.get("name") or "").strip().lower()
        if home_id is not None and tid is not None and int(tid) == int(home_id):
            return "home"
        if away_id is not None and tid is not None and int(tid) == int(away_id):
            return "away"
        if home_name and name and name == home_name.strip().lower():
            return "home"
        if away_name and name and name == away_name.strip().lower():
            return "away"
        return None

    assigned: dict[str, dict] = {}
    leftover: list[dict] = []
    for block in statistics_response:
        side = _side_for(block)
        if side and side not in assigned:
            assigned[side] = block
        else:
            leftover.append(block)
    for side in ("home", "away"):
        if side not in assigned and leftover:
            assigned[side] = leftover.pop(0)

    for side, block in assigned.items():
        for row in block.get("statistics", []):
            key = _norm(row.get("type", ""))
            value = _parse_int(row.get("value"))
            for field, aliases in STAT_ALIASES.items():
                if key in aliases:
                    result[side][field] = value

    # Fallback estimates when Attacks / Dangerous Attacks are missing
    for side in ("home", "away"):
        s = result[side]
        if s["attacks"] == 0 and (s["shot_on"] or s["shot_off"] or s["corners"]):
            s["attacks"] = max(
                s["shot_on"] * 4 + s["shot_off"] * 3 + s["corners"] * 2, s["possession"]
            )
        if s["dangerous_attacks"] == 0 and (s["shot_on"] or s["shot_off"] or s["corners"]):
            s["dangerous_attacks"] = max(
                s["shot_on"] * 3 + s["shot_off"] * 2 + s["corners"] * 2, 1
            )

    return result
