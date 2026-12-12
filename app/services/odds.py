"""Bookmaker odds — pre-match (/odds) and in-play (/odds/live)."""

from __future__ import annotations

import re
import time
from datetime import timedelta
from typing import Any

from app.config import Config
from app.services.api_football import ApiFootballClient, ApiFootballError
from app.timeutil import format_dt, now as app_now, parse_api_datetime

_LIVE_CACHE: dict[str, Any] = {"at": 0.0, "by_fixture": {}, "error": None}
_PRE_CACHE: dict[str, Any] = {"at": 0.0, "by_fixture": {}, "error": None, "days": ()}
# fixture_id -> timestamp of last on-demand miss (avoid re-hitting API)
_FIXTURE_MISS_CACHE: dict[int, float] = {}
_FIXTURE_MISS_TTL = 600  # seconds

_AH_RE = re.compile(r"^(home|away)\s*([+-]?\d+(?:\.\d+)?)$", re.IGNORECASE)


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        n = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if n <= 1.0:
        return None
    return round(n, 3)


def _norm_name(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _market_kind(name: str) -> str | None:
    n = _norm_name(name)
    if n in {"match winner", "fulltime result", "full time result", "1x2"}:
        return "1x2"
    if n in {"both teams score", "both teams to score", "btts"}:
        return "btts"
    if n in {"goals over/under", "goals over under", "total goals", "over/under"}:
        return "ou"
    if n in {"asian handicap", "handicap", "asian handicap (0-0)"}:
        return "ah"
    return None


def _value_key(raw: str) -> str:
    return _norm_name(raw).replace(":", "")


def _parse_1x2(values: list[dict]) -> dict | None:
    home = draw = away = None
    for row in values or []:
        key = _value_key(str(row.get("value") or ""))
        odd = _to_float(row.get("odd"))
        if odd is None:
            continue
        if key in {"home", "1"}:
            home = odd
        elif key in {"draw", "x"}:
            draw = odd
        elif key in {"away", "2"}:
            away = odd
    if home is None or draw is None or away is None:
        return None
    return {"home": home, "draw": draw, "away": away}


def _parse_btts(values: list[dict]) -> dict | None:
    yes = no = None
    for row in values or []:
        key = _value_key(str(row.get("value") or ""))
        odd = _to_float(row.get("odd"))
        if odd is None:
            continue
        if key in {"yes", "y"}:
            yes = odd
        elif key in {"no", "n"}:
            no = odd
    if yes is None or no is None:
        return None
    return {"yes": yes, "no": no}


def _parse_ou25(values: list[dict]) -> dict | None:
    over = under = None
    for row in values or []:
        key = _value_key(str(row.get("value") or ""))
        odd = _to_float(row.get("odd"))
        if odd is None:
            continue
        if key in {"over 2.5", "over2.5", "o 2.5", "o2.5"}:
            over = odd
        elif key in {"under 2.5", "under2.5", "u 2.5", "u2.5"}:
            under = odd
    if over is None or under is None:
        return None
    return {"line": 2.5, "over": over, "under": under}


def _parse_ah(values: list[dict]) -> dict | None:
    """Pick the most balanced Asian Handicap line (home perspective)."""
    pairs: dict[float, dict[str, Any]] = {}
    for row in values or []:
        if row.get("suspended"):
            continue
        label = str(row.get("value") or "").strip()
        odd = _to_float(row.get("odd"))
        if odd is None:
            continue
        m = _AH_RE.match(label)
        if not m:
            continue
        side = m.group(1).lower()
        try:
            printed = float(m.group(2))
        except ValueError:
            continue
        # API often labels both sides with the same signed number
        # ("Home -0.5" / "Away -0.5") — pair by absolute line.
        key = abs(printed)
        bucket = pairs.setdefault(
            key,
            {"line": None, "home": None, "away": None, "main": False},
        )
        if side == "home":
            bucket["home"] = odd
            bucket["line"] = printed
        else:
            bucket["away"] = odd
            if bucket["line"] is None:
                bucket["line"] = -printed
        if row.get("main"):
            bucket["main"] = True

    candidates = [
        p
        for p in pairs.values()
        if p.get("home") is not None and p.get("away") is not None and p.get("line") is not None
    ]
    if not candidates:
        return None
    pool = [p for p in candidates if p.get("main")] or candidates

    def score(p: dict) -> tuple:
        return (abs((p["home"] or 0) - (p["away"] or 0)), abs(p["line"] or 0))

    best = min(pool, key=score)
    return {"line": best["line"], "home": best["home"], "away": best["away"]}


def _extract_markets_from_bets(bets: list[dict]) -> dict:
    markets: dict[str, Any] = {}
    for bet in bets or []:
        kind = _market_kind(str(bet.get("name") or ""))
        if not kind or kind in markets:
            continue
        values = bet.get("values") or []
        if kind == "1x2":
            parsed = _parse_1x2(values)
        elif kind == "btts":
            parsed = _parse_btts(values)
        elif kind == "ou":
            parsed = _parse_ou25(values)
        elif kind == "ah":
            parsed = _parse_ah(values)
        else:
            parsed = None
        if parsed:
            markets[kind] = parsed
    return markets


def _pick_bookmaker(bookmakers: list[dict]) -> dict | None:
    if not bookmakers:
        return None
    preferred = Config.odds_bookmaker_ids()
    by_id = {int(b.get("id") or 0): b for b in bookmakers if b.get("id") is not None}
    for bid in preferred:
        if bid in by_id:
            return by_id[bid]
    for b in bookmakers:
        for bet in b.get("bets") or []:
            if _market_kind(str(bet.get("name") or "")) == "1x2":
                return b
    return bookmakers[0]


def _compact_payload(
    *,
    fixture_id: int,
    mode: str,
    bookmaker: str | None,
    updated_at: str | None,
    markets: dict,
    flags: dict | None = None,
) -> dict | None:
    if not markets:
        return None
    return {
        "fixture_id": int(fixture_id),
        "mode": mode,
        "bookmaker": bookmaker,
        "updated_at": updated_at,
        "markets": markets,
        "flags": flags or {},
    }


def normalize_prematch_item(item: dict) -> dict | None:
    fixture = item.get("fixture") or {}
    fixture_id = fixture.get("id")
    if not fixture_id:
        return None
    bookmaker = _pick_bookmaker(item.get("bookmakers") or [])
    if not bookmaker:
        return None
    markets = _extract_markets_from_bets(bookmaker.get("bets") or [])
    updated = item.get("update")
    return _compact_payload(
        fixture_id=int(fixture_id),
        mode="prematch",
        bookmaker=bookmaker.get("name"),
        updated_at=format_dt(parse_api_datetime(updated), with_tz=True) if updated else None,
        markets=markets,
    )


def normalize_live_item(item: dict) -> dict | None:
    fixture = item.get("fixture") or {}
    fixture_id = fixture.get("id")
    if not fixture_id:
        return None

    markets: dict[str, Any] = {}
    bookmaker_name = None
    raw_odds = item.get("odds") or []

    if raw_odds and isinstance(raw_odds[0], dict) and "values" in raw_odds[0]:
        markets = _extract_markets_from_bets(raw_odds)
    elif raw_odds and isinstance(raw_odds[0], dict) and "bets" in raw_odds[0]:
        bm = _pick_bookmaker(raw_odds)
        if bm:
            bookmaker_name = bm.get("name")
            markets = _extract_markets_from_bets(bm.get("bets") or [])
    elif item.get("bookmakers"):
        bm = _pick_bookmaker(item.get("bookmakers") or [])
        if bm:
            bookmaker_name = bm.get("name")
            markets = _extract_markets_from_bets(bm.get("bets") or [])

    flags = item.get("status") or {}
    updated = item.get("update")
    return _compact_payload(
        fixture_id=int(fixture_id),
        mode="live",
        bookmaker=bookmaker_name or "Live",
        updated_at=format_dt(parse_api_datetime(updated), with_tz=True) if updated else None,
        markets=markets,
        flags={
            "stopped": bool(flags.get("stopped")),
            "blocked": bool(flags.get("blocked")),
            "finished": bool(flags.get("finished")),
        },
    )


def _odds_available() -> bool:
    return bool(
        Config.ODDS_ENABLED
        and Config.data_source() == "api-football"
        and Config.API_FOOTBALL_KEY
    )


def refresh_live_odds(force: bool = False) -> dict:
    from app.services import api_budget
    from app.services.api_football import ApiFootballBudgetError

    now = time.time()
    ttl = max(15, Config.ODDS_LIVE_CACHE_SECONDS)
    # TTL applies even when the last successful fetch was empty
    if not force and _LIVE_CACHE["at"] and (now - _LIVE_CACHE["at"]) < ttl:
        return {
            "ok": True,
            "cached": True,
            "count": len(_LIVE_CACHE["by_fixture"]),
            "age_seconds": int(now - _LIVE_CACHE["at"]),
            "error": _LIVE_CACHE.get("error"),
        }

    if not _odds_available():
        _LIVE_CACHE.update({"at": now, "by_fixture": {}, "error": "odds_disabled"})
        return {"ok": False, "cached": False, "count": 0, "error": "odds_disabled"}

    if not force and not api_budget.can_request(1, critical=False):
        _LIVE_CACHE["error"] = "budget"
        _LIVE_CACHE["at"] = now
        return {
            "ok": False,
            "cached": True,
            "count": len(_LIVE_CACHE["by_fixture"]),
            "age_seconds": 0,
            "error": "budget",
        }

    by_fixture: dict[int, dict] = {}
    err = None
    try:
        client = ApiFootballClient()
        data = client.odds_live()
        for raw in data.get("response") or []:
            row = normalize_live_item(raw)
            if row:
                by_fixture[row["fixture_id"]] = row
    except ApiFootballBudgetError as exc:
        err = str(exc)
    except ApiFootballError as exc:
        err = str(exc)
    except Exception as exc:
        err = str(exc)

    if err is None:
        # Success (even if empty) — ended matches must drop off the live feed
        _LIVE_CACHE["by_fixture"] = by_fixture
        _LIVE_CACHE["at"] = now
        _LIVE_CACHE["error"] = None
    else:
        # Transient failure — keep previous odds, retry after TTL
        _LIVE_CACHE["error"] = err
        _LIVE_CACHE["at"] = now

    return {
        "ok": err is None,
        "cached": False,
        "count": len(_LIVE_CACHE["by_fixture"]),
        "age_seconds": 0,
        "error": err,
    }


def refresh_prematch_odds(force: bool = False, days: int = 2) -> dict:
    from app.services import api_budget
    from app.services.api_football import ApiFootballBudgetError

    now = time.time()
    ttl = max(60, Config.ODDS_PREMATCH_CACHE_SECONDS)
    day_keys = tuple(
        (app_now() + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(max(1, days))
    )
    if (
        not force
        and _PRE_CACHE["at"]
        and _PRE_CACHE.get("days") == day_keys
        and (now - _PRE_CACHE["at"]) < ttl
    ):
        return {
            "ok": True,
            "cached": True,
            "count": len(_PRE_CACHE["by_fixture"]),
            "age_seconds": int(now - _PRE_CACHE["at"]),
            "error": _PRE_CACHE.get("error"),
        }

    if not _odds_available():
        _PRE_CACHE.update(
            {"at": now, "by_fixture": {}, "error": "odds_disabled", "days": day_keys}
        )
        return {"ok": False, "cached": False, "count": 0, "error": "odds_disabled"}

    # Prematch batch can cost several pages — bail early when soft budget is tight.
    pages_estimate = max(1, min(Config.ODDS_PREMATCH_MAX_PAGES, 10)) * max(1, days)
    if not force and not api_budget.can_request(pages_estimate, critical=False):
        _PRE_CACHE["error"] = "budget"
        _PRE_CACHE["at"] = now
        _PRE_CACHE["days"] = day_keys
        return {
            "ok": False,
            "cached": True,
            "count": len(_PRE_CACHE["by_fixture"]),
            "age_seconds": 0,
            "error": "budget",
        }

    by_fixture: dict[int, dict] = {}
    err = None
    preferred = Config.odds_bookmaker_ids()
    bookmaker = preferred[0] if preferred else 8
    max_pages = max(1, min(Config.ODDS_PREMATCH_MAX_PAGES, 10))

    try:
        client = ApiFootballClient()
        for day in day_keys:
            page = 1
            total_pages = 1
            while page <= total_pages and page <= max_pages:
                data = client.odds_prematch(date=day, bookmaker=bookmaker, page=page)
                paging = data.get("paging") or {}
                total_pages = int(paging.get("total") or 1)
                for raw in data.get("response") or []:
                    row = normalize_prematch_item(raw)
                    if row:
                        by_fixture[row["fixture_id"]] = row
                page += 1
                if not api_budget.can_request(1, critical=False):
                    break
            if not api_budget.can_request(1, critical=False):
                break
    except ApiFootballBudgetError as exc:
        err = str(exc)
    except ApiFootballError as exc:
        err = str(exc)
    except Exception as exc:
        err = str(exc)

    if err is None:
        _PRE_CACHE["by_fixture"] = by_fixture
        _PRE_CACHE["at"] = now
        _PRE_CACHE["error"] = None
        _PRE_CACHE["days"] = day_keys
    else:
        # Transient failure — keep previous odds, retry after TTL
        _PRE_CACHE["error"] = err
        _PRE_CACHE["at"] = now

    return {
        "ok": err is None,
        "cached": False,
        "count": len(_PRE_CACHE["by_fixture"]),
        "age_seconds": 0,
        "error": err,
        "days": list(day_keys),
    }


_TC_ODDS_CACHE: dict[str, Any] = {"at": 0.0, "by_fixture": {}}


def _load_totalcorner_odds() -> dict[int, dict]:
    now = time.time()
    if _TC_ODDS_CACHE["by_fixture"] and (now - _TC_ODDS_CACHE["at"]) < 10:
        return _TC_ODDS_CACHE["by_fixture"]
    try:
        from app.db import get_scrape_cache

        raw_map, _ = get_scrape_cache("totalcorner_odds")
    except Exception:
        raw_map = None
    out: dict[int, dict] = {}
    for k, v in (raw_map or {}).items():
        try:
            fid = int(k)
        except (TypeError, ValueError):
            continue
        if not isinstance(v, dict):
            continue
        markets = {}
        if v.get("ah"):
            markets["ah"] = v["ah"]
        if v.get("ou"):
            markets["ou"] = v["ou"]
        if v.get("corner_line"):
            markets["corner_line"] = v["corner_line"]
        out[fid] = {
            "bookmaker": "TotalCorner",
            "mode": "live",
            "markets": markets,
        }
    _TC_ODDS_CACHE["at"] = now
    _TC_ODDS_CACHE["by_fixture"] = out
    return out


def get_odds_for_fixture(fixture_id: int, force: bool = False) -> dict | None:
    """Prefer live odds, fall back to pre-match cache / on-demand fetch."""
    if not fixture_id:
        return None
    fid = int(fixture_id)
    if Config.data_source() in {"totalcorner", "db-only"}:
        return _load_totalcorner_odds().get(fid)
    refresh_live_odds(force=force)
    live = (_LIVE_CACHE.get("by_fixture") or {}).get(fid)
    if live and live.get("markets"):
        return live

    refresh_prematch_odds(force=False)
    pre = (_PRE_CACHE.get("by_fixture") or {}).get(fid)
    if pre and pre.get("markets"):
        return pre

    if not _odds_available():
        return None

    # Negative cache: don't re-hit the API for fixtures known to have no odds
    from app.services import api_budget

    now = time.time()
    missed_at = _FIXTURE_MISS_CACHE.get(fid)
    if missed_at and (now - missed_at) < _FIXTURE_MISS_TTL:
        return None
    if not force and not api_budget.can_request(1, critical=False):
        return pre

    try:
        client = ApiFootballClient()
        preferred = Config.odds_bookmaker_ids()
        data = client.odds_prematch(
            fixture_id=fid,
            bookmaker=preferred[0] if preferred else None,
        )
        rows = data.get("response") or []
        if not rows and preferred and api_budget.can_request(1, critical=False):
            data = client.odds_prematch(fixture_id=fid)
            rows = data.get("response") or []
        if rows:
            row = normalize_prematch_item(rows[0])
            if row:
                _PRE_CACHE.setdefault("by_fixture", {})[fid] = row
                _FIXTURE_MISS_CACHE.pop(fid, None)
                return row
        _FIXTURE_MISS_CACHE[fid] = now
    except Exception:
        return pre
    return None


def attach_odds(
    items: list[dict],
    fixture_key: str = "fixture_id",
    *,
    fetch_prematch: bool = True,
) -> list[dict]:
    """Enrich match dicts with compact `odds` when available."""
    if not items:
        return items
    if Config.data_source() in {"totalcorner", "db-only"}:
        tc_map = _load_totalcorner_odds()
        for item in items:
            fid = item.get(fixture_key) or item.get("api_fixture_id")
            if not fid:
                item["odds"] = None
                continue
            existing = item.get("odds")
            if existing and isinstance(existing, dict) and "markets" in existing:
                continue
            item["odds"] = tc_map.get(int(fid))
        return items
    refresh_live_odds(force=False)
    if fetch_prematch:
        refresh_prematch_odds(force=False)
    live_map = _LIVE_CACHE.get("by_fixture") or {}
    pre_map = _PRE_CACHE.get("by_fixture") or {}
    for item in items:
        fid = item.get(fixture_key) or item.get("api_fixture_id")
        if not fid:
            item["odds"] = None
            continue
        item["odds"] = live_map.get(int(fid)) or pre_map.get(int(fid))
    return items


def odds_board_summary(*, refresh: bool = False) -> dict:
    """Return cache status. Does not hit the API unless refresh=True.

    Live/upcoming routes already call attach_odds which warms the caches.
    """
    if refresh:
        refresh_live_odds(force=False)
        refresh_prematch_odds(force=False)
    from app.services import api_budget

    return {
        "live": {
            "count": len(_LIVE_CACHE.get("by_fixture") or {}),
            "age_seconds": int(time.time() - _LIVE_CACHE["at"]) if _LIVE_CACHE["at"] else None,
            "error": _LIVE_CACHE.get("error"),
        },
        "prematch": {
            "count": len(_PRE_CACHE.get("by_fixture") or {}),
            "age_seconds": int(time.time() - _PRE_CACHE["at"]) if _PRE_CACHE["at"] else None,
            "error": _PRE_CACHE.get("error"),
            "days": list(_PRE_CACHE.get("days") or ()),
        },
        "enabled": _odds_available(),
        "budget": api_budget.snapshot(),
    }
