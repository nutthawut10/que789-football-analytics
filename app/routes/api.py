import threading
import time
from flask import Blueprint, jsonify, request

from app.config import Config
from app.i18n import get_locale, set_locale
from app.services.conditions import (
    count_unread_alerts,
    create_condition,
    delete_condition,
    evaluate_live_conditions,
    get_condition,
    get_notify_settings,
    list_alerts,
    install_missing_presets,
    get_condition_guide,
    list_condition_guides,
    list_conditions,
    live_condition_zone,
    mark_alerts_read,
    save_notify_settings,
    send_telegram_test,
    update_condition,
    PRESETS,
)
from app.services.demo_data import seed_demo_matches
from app.services.forward_test import forward_test_condition, prepare_forward_samples
from app.services.odds import attach_odds, get_odds_for_fixture, odds_board_summary
from app.services.queries import (
    get_match_detail,
    list_history_matches,
    list_live_matches,
    search_matches,
)
from app.services.soccer789_pack import pack_label
from app.services.sync import backfill_history_archives, get_last_sync, sync_live_matches
from app.services.upcoming import get_upcoming_matches
from app.services.watchlist import add_watch, list_watchlist, remove_watch

api_bp = Blueprint("api", __name__, url_prefix="/api")

_MICRO_CACHE: dict[str, tuple[float, dict]] = {}
_MICRO_LOCK = threading.Lock()
_MICRO_TTL = 5.0
# Match pages the board warmer should keep hot. The UI polls every 15s,
# which is the same as the cache lifetime, so an unwatched cache always misses.
_RECENT_MATCHES: list[tuple[int, str]] = []


def _cache_get(key: str, ttl: float = _MICRO_TTL):
    now = time.monotonic()
    with _MICRO_LOCK:
        entry = _MICRO_CACHE.get(key)
        if entry and (now - entry[0]) < ttl:
            return entry[1]
    return None


def _cache_set(key: str, payload: dict) -> dict:
    with _MICRO_LOCK:
        if len(_MICRO_CACHE) > 120:
            _MICRO_CACHE.clear()
        _MICRO_CACHE[key] = (time.monotonic(), payload)
    return payload


def _cache_invalidate(*prefixes: str) -> None:
    with _MICRO_LOCK:
        if not prefixes:
            _MICRO_CACHE.clear()
            return
        for k in list(_MICRO_CACHE.keys()):
            if any(k.startswith(p) for p in prefixes):
                _MICRO_CACHE.pop(k, None)


def _int_arg(name: str, default: int, lo: int | None = None, hi: int | None = None) -> int:
    raw = request.args.get(name, default)
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = int(default)
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


@api_bp.get("/health")
def health():
    from app.services import api_budget
    from app.timeutil import now as app_now

    return jsonify(
        {
            "ok": True,
            "mode": Config.data_source(),
            "database": Config.MYSQL_DATABASE,
            "timezone": Config.APP_TIMEZONE,
            "server_time": app_now().strftime("%Y-%m-%d %H:%M:%S") + " ICT",
            "api_plan": Config.API_PLAN,
            "budget": api_budget.snapshot(),
            "sync": get_last_sync(),
        }
    )


def warm_live_board(sync_info: dict | None = None) -> dict:
    """Build the live-board payload and store it so the next poll is a cache hit."""
    matches = list_live_matches()
    try:
        # Live board: prefer /odds/live; use warm prematch cache only (no cold fetch)
        attach_odds(matches, fixture_key="api_fixture_id", fetch_prematch=False)
    except Exception:
        for m in matches:
            m.setdefault("odds", None)
    try:
        zone = live_condition_zone(matches)
    except Exception as exc:
        zone = {"count": 0, "hits": 0, "near": 0, "items": [], "error": str(exc)}
    payload = {
        "count": len(matches),
        "matches": matches,
        "condition_zone": zone,
        "mode": Config.data_source(),
        "sync": sync_info or get_last_sync(),
        "odds": odds_board_summary(),
    }
    return _cache_set("live", payload)


@api_bp.get("/matches/live")
def live_matches():
    auto = request.args.get("sync", "0") == "1"
    if not auto:
        cached = _cache_get("live", ttl=15.0)
        if cached is not None:
            return jsonify(cached)
    sync_info = None
    if auto:
        try:
            sync_info = sync_live_matches(force=False)
        except Exception as exc:
            sync_info = {"ok": False, "error": str(exc)}
    return jsonify(warm_live_board(sync_info))


@api_bp.get("/matches/upcoming")
def upcoming_matches():
    force = request.args.get("force", "0") == "1"
    limit = _int_arg("limit", 36, 5, 60)
    try:
        data = get_upcoming_matches(limit=limit, force=force)
        try:
            attach_odds(data.get("matches") or [], fixture_key="fixture_id")
        except Exception:
            for m in data.get("matches") or []:
                m.setdefault("odds", None)
        data["odds"] = odds_board_summary()
        return jsonify({"mode": Config.data_source(), **data})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc), "matches": [], "count": 0}), 500


@api_bp.get("/matches/search")
def matches_search():
    q = request.args.get("q", "")
    limit = _int_arg("limit", 30, 1, 80)
    try:
        return jsonify({"ok": True, **search_matches(q, limit=limit)})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc), "matches": [], "count": 0}), 500


@api_bp.get("/watchlist")
def watchlist_list():
    try:
        rows = list_watchlist()
        return jsonify({"ok": True, "items": rows, "count": len(rows)})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc), "items": []}), 500


@api_bp.post("/watchlist")
def watchlist_add():
    payload = request.get_json(silent=True) or {}
    try:
        row = add_watch(
            match_id=payload.get("match_id"),
            api_fixture_id=payload.get("api_fixture_id"),
            note=payload.get("note") or "",
        )
        return jsonify({"ok": True, "item": row}), 201
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@api_bp.delete("/watchlist")
def watchlist_remove():
    payload = request.get_json(silent=True) or {}
    try:
        ok = remove_watch(
            match_id=payload.get("match_id"),
            api_fixture_id=payload.get("api_fixture_id"),
        )
        return jsonify({"ok": ok})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@api_bp.get("/status")
def api_status():
    from app.services import api_budget
    from app.timeutil import now as app_now

    budget = api_budget.snapshot()
    sync = get_last_sync()
    # Avoid nesting a second full budget blob inside sync (same numbers)
    sync_out = {k: v for k, v in (sync or {}).items() if k != "budget"}
    return jsonify(
        {
            "ok": True,
            "mode": Config.data_source(),
            "api_plan": Config.API_PLAN,
            "timezone": Config.APP_TIMEZONE,
            "server_time": app_now().strftime("%Y-%m-%d %H:%M:%S") + " ICT",
            "budget": budget,
            "sync": sync_out,
            "knobs": {
                "sync_interval": Config.SYNC_INTERVAL_SECONDS,
                "ui_refresh": Config.UI_REFRESH_SECONDS,
                "stats_per_sync": Config.API_STATS_PER_SYNC,
                "stats_gap": Config.API_STATS_GAP_SECONDS,
                "archive_per_sync": Config.API_ARCHIVE_PER_SYNC,
                "daily_budget": Config.API_DAILY_BUDGET,
                "budget_reserve": Config.API_BUDGET_RESERVE,
                "odds_live_cache": Config.ODDS_LIVE_CACHE_SECONDS,
                "odds_enabled": Config.ODDS_ENABLED,
            },
        }
    )


@api_bp.get("/matches/history")
def history_matches():
    page = request.args.get("page")
    limit = _int_arg("limit", 24, 1, 100)
    if page is not None and str(page).isdigit():
        page_n = max(1, int(page))
        offset = (page_n - 1) * limit
    else:
        offset = _int_arg("offset", 0, 0, 100000)
    q = request.args.get("q", "")
    chart = request.args.get("chart", "all")
    ckey = f"history:{limit}:{offset}:{q}:{chart}"
    cached = _cache_get(ckey, ttl=10.0)
    if cached is not None:
        return jsonify(cached)
    data = list_history_matches(limit=limit, offset=offset, q=q, chart=chart)
    return jsonify(_cache_set(ckey, {"ok": True, "mode": Config.data_source(), **data}))


def _remember_match(match_id: int) -> None:
    pair = (int(match_id), get_locale())
    with _MICRO_LOCK:
        _RECENT_MATCHES[:] = [p for p in _RECENT_MATCHES if p != pair]
        _RECENT_MATCHES.insert(0, pair)
        del _RECENT_MATCHES[2:]


def _build_match_payload(match_id: int, sync_info: dict | None = None) -> dict | None:
    data = get_match_detail(match_id)
    if not data:
        return None

    if Config.data_source() == "api-football":
        # Auto-repair blank charts (zeros across the board) from events
        try:
            from app.db import db_cursor
            from app.services.api_football import ApiFootballClient
            from app.services.sync import _repair_blank_chart_from_events, _series_is_blank

            fid = data.get("api_fixture_id")
            if fid and (data.get("home_goals", 0) + data.get("away_goals", 0) > 0):
                with db_cursor(commit=True) as cur:
                    if _series_is_blank(cur, match_id):
                        repaired = _repair_blank_chart_from_events(
                            ApiFootballClient(),
                            cur,
                            match_id=match_id,
                            fixture_id=int(fid),
                            home_name=data.get("home_name") or "Home",
                            away_name=data.get("away_name") or "Away",
                            elapsed=int(data.get("elapsed") or 90),
                            goals=(
                                int(data.get("home_goals") or 0),
                                int(data.get("away_goals") or 0),
                            ),
                            critical=True,
                        )
                        if repaired:
                            data = get_match_detail(match_id) or data
                            data["chart_repaired"] = repaired
        except Exception:
            pass

    data["mode"] = Config.data_source()
    data["sync"] = sync_info or get_last_sync()
    try:
        fid = data.get("api_fixture_id")
        data["odds"] = get_odds_for_fixture(fid) if fid else None
    except Exception:
        data["odds"] = None
    return data


def warm_recent_matches() -> None:
    """Rebuild charts that were opened recently so the 15s poll does not wait."""
    with _MICRO_LOCK:
        pairs = list(_RECENT_MATCHES)
    for match_id, lang in pairs:
        try:
            set_locale(lang)
            data = _build_match_payload(match_id)
        except Exception:
            continue
        if not data:
            continue
        if data.get("is_history"):
            with _MICRO_LOCK:
                _RECENT_MATCHES[:] = [p for p in _RECENT_MATCHES if p[0] != match_id]
            continue
        _cache_set(f"match:{match_id}:{lang}", data)


@api_bp.get("/matches/<int:match_id>")
def match_detail(match_id: int):
    auto = request.args.get("sync", "0") == "1"
    if not auto:
        cached = _cache_get(f"match:{match_id}:{get_locale()}", ttl=15.0)
        if cached is not None:
            _remember_match(match_id)
            return jsonify(cached)
    sync_info = None
    if auto:
        try:
            sync_info = sync_live_matches(force=False)
        except Exception as exc:
            sync_info = {"ok": False, "error": str(exc)}
    data = _build_match_payload(match_id, sync_info)
    if not data:
        return jsonify({"error": "Match not found"}), 404
    _remember_match(match_id)
    return jsonify(_cache_set(f"match:{match_id}:{get_locale()}", data))


@api_bp.get("/odds/summary")
def odds_summary():
    return jsonify({"ok": True, "mode": Config.data_source(), **odds_board_summary()})


@api_bp.get("/odds/fixture/<int:fixture_id>")
def odds_fixture(fixture_id: int):
    force = request.args.get("force", "0") == "1"
    try:
        row = get_odds_for_fixture(fixture_id, force=force)
        return jsonify(
            {
                "ok": True,
                "fixture_id": fixture_id,
                "odds": row,
                "mode": Config.data_source(),
            }
        )
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc), "odds": None}), 500


@api_bp.post("/sync")
def sync_now():
    force = True
    if request.is_json and request.json is not None:
        force = bool(request.json.get("force", True))
    try:
        result = sync_live_matches(force=force)
        _cache_invalidate("live", "match:")
        return jsonify({"ok": True, **result})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@api_bp.post("/history/backfill")
def history_backfill():
    limit = 20
    if request.is_json and request.json is not None:
        limit = int(request.json.get("limit", 20))
    try:
        return jsonify(backfill_history_archives(limit=limit))
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


def _present_condition(row: dict) -> dict:
    """Copy a condition row and attach the locale label. The stored name stays put."""
    shown = dict(row)
    code = shown.get("code") or ""
    shown["display_name"] = pack_label(code, shown.get("name") or "")
    guide = get_condition_guide(
        shown.get("name") or "", shown.get("rules") or {}, shown.get("description")
    )
    summary = guide.get("summary") if isinstance(guide, dict) else ""
    if summary:
        shown["display_description"] = summary
    return shown


@api_bp.get("/conditions")
def conditions_list():
    rows = list_conditions()
    presets = []
    for preset in PRESETS:
        item = dict(preset)
        item["display_name"] = pack_label(preset.get("code"), preset.get("name") or "")
        presets.append(item)
    return jsonify(
        {
            "ok": True,
            "conditions": [_present_condition(row) for row in rows],
            "presets": presets,
            "guides": list_condition_guides(rows),
        }
    )


@api_bp.post("/conditions/install-presets")
def conditions_install_presets():
    """Insert any missing Soccer789 preset pack conditions."""
    try:
        return jsonify(install_missing_presets())
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@api_bp.get("/conditions/<int:condition_id>")
def conditions_get(condition_id: int):
    row = get_condition(condition_id)
    if not row:
        return jsonify({"ok": False, "error": "Not found"}), 404
    return jsonify({"ok": True, "condition": _present_condition(row)})


@api_bp.post("/conditions")
def conditions_create():
    payload = request.get_json(silent=True) or {}
    row = create_condition(payload)
    return jsonify({"ok": True, "condition": _present_condition(row)}), 201


@api_bp.put("/conditions/<int:condition_id>")
def conditions_update(condition_id: int):
    payload = request.get_json(silent=True) or {}
    row = update_condition(condition_id, payload)
    if not row:
        return jsonify({"ok": False, "error": "Not found"}), 404
    return jsonify({"ok": True, "condition": _present_condition(row)})


@api_bp.delete("/conditions/<int:condition_id>")
def conditions_delete(condition_id: int):
    ok = delete_condition(condition_id)
    if not ok:
        return jsonify({"ok": False, "error": "Not found"}), 404
    return jsonify({"ok": True})


@api_bp.post("/conditions/evaluate")
def conditions_evaluate():
    try:
        return jsonify({"ok": True, **evaluate_live_conditions()})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@api_bp.get("/alerts")
def alerts_list():
    unread = request.args.get("unread", "0") == "1"
    limit = _int_arg("limit", 50, 1, 200)
    ckey = f"alerts:{unread}:{limit}"
    cached = _cache_get(ckey)
    if cached is not None:
        return jsonify(cached)
    rows = list_alerts(limit=limit, unread_only=unread)
    return jsonify(_cache_set(ckey, {"ok": True, "alerts": rows, "unread": count_unread_alerts()}))


@api_bp.post("/alerts/read")
def alerts_read():
    payload = request.get_json(silent=True) or {}
    ids = payload.get("ids")
    count = mark_alerts_read(ids if isinstance(ids, list) else None)
    _cache_invalidate("alerts:")
    return jsonify({"ok": True, "updated": count})


@api_bp.post("/forward-test")
def forward_test_run():
    payload = request.get_json(silent=True) or {}
    condition_id = payload.get("condition_id")
    # Omit / null / 0 → test every eligible finished match
    limit_matches = payload.get("limit_matches")
    include_disabled = bool(payload.get("include_disabled"))
    cid = int(condition_id) if condition_id else None
    ckey = f"ft:{cid}:{limit_matches}:{include_disabled}"
    if not payload.get("force"):
        cached = _cache_get(ckey, ttl=30.0)
        if cached is not None:
            return jsonify(cached)
    try:
        res = forward_test_condition(
            condition_id=cid,
            limit_matches=limit_matches,
            include_disabled=include_disabled,
        )
        return jsonify(_cache_set(ckey, res))
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@api_bp.post("/forward-test/prepare")
def forward_test_prepare():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify(
            prepare_forward_samples(
                days=int(payload.get("days") or 2),
                max_fixtures=int(payload.get("max_fixtures") or 20),
            )
        )
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@api_bp.get("/notify/settings")
def notify_get():
    return jsonify({"ok": True, **get_notify_settings(public=True)})


@api_bp.post("/notify/settings")
def notify_save():
    payload = request.get_json(silent=True) or {}
    save_notify_settings(payload)
    return jsonify({"ok": True, **get_notify_settings(public=True)})


@api_bp.post("/notify/test")
def notify_test():
    payload = request.get_json(silent=True) or {}
    result = send_telegram_test(payload.get("message"))
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@api_bp.get("/i18n")
def i18n_catalog():
    from app.i18n import catalog_for, get_locale

    lang = get_locale()
    return jsonify({"ok": True, "lang": lang, "messages": catalog_for(lang)})


@api_bp.post("/i18n/lang")
def i18n_set_lang():
    from flask import make_response
    from app.i18n import COOKIE_NAME, catalog_for, normalize_lang, set_locale

    payload = request.get_json(silent=True) or {}
    lang = set_locale(normalize_lang(payload.get("lang")))
    resp = make_response(jsonify({"ok": True, "lang": lang, "messages": catalog_for(lang)}))
    resp.set_cookie(
        COOKIE_NAME,
        lang,
        max_age=60 * 60 * 24 * 365,
        samesite="Lax",
        path="/",
    )
    return resp


@api_bp.post("/demo/reseed")
def reseed_demo():
    if Config.data_source() != "demo":
        return jsonify({"ok": False, "error": "Enable DEMO_MODE / DATA_SOURCE=demo first"}), 400
    force = request.json.get("force", True) if request.is_json else True
    count = seed_demo_matches(force=bool(force))
    return jsonify({"ok": True, "matches": count})
