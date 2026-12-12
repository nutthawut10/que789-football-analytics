"""Match-page intelligence pack for Que789 / Soccer789-style analysis."""

from __future__ import annotations

from typing import Any

from app.db import db_cursor
from app.i18n import translate
from app.services.analyzer import analyze_match
from app.services.conditions import (
    list_conditions,
    probe_match_conditions,
    short_label,
)
from app.timeutil import format_dt


def _tr(key: str, **kwargs) -> str:
    try:
        return translate(key, None, **kwargs)
    except Exception:
        return translate(key, "en", **kwargs)


def _snap_at(snaps: list[dict], minute: int) -> dict:
    best = snaps[0]
    for s in snaps:
        if int(s.get("minute") or 0) <= minute:
            best = s
        else:
            break
    return best


def _shots_recorded(row: dict | None) -> bool:
    if not row:
        return False
    keys = ("shot_on_home", "shot_on_away", "shot_off_home", "shot_off_away")
    return any(_i(row, key) > 0 for key in keys)


def _i(row: dict | None, key: str, default: int = 0) -> int:
    if not row:
        return default
    try:
        return int(row.get(key) if row.get(key) is not None else default)
    except (TypeError, ValueError):
        return default


def _window_block(snaps: list[dict], minute: int, window: int) -> dict:
    if not snaps:
        return {"window": window, "ready": False}
    last = _snap_at(snaps, minute)
    past = _snap_at(snaps, max(0, minute - window))
    h_da = _i(last, "dang_attacks_home") - _i(past, "dang_attacks_home")
    a_da = _i(last, "dang_attacks_away") - _i(past, "dang_attacks_away")
    h_sh = (_i(last, "shot_on_home") + _i(last, "shot_off_home")) - (
        _i(past, "shot_on_home") + _i(past, "shot_off_home")
    )
    a_sh = (_i(last, "shot_on_away") + _i(last, "shot_off_away")) - (
        _i(past, "shot_on_away") + _i(past, "shot_off_away")
    )
    h_on = _i(last, "shot_on_home") - _i(past, "shot_on_home")
    a_on = _i(last, "shot_on_away") - _i(past, "shot_on_away")
    h_cor = _i(last, "corners_home") - _i(past, "corners_home")
    a_cor = _i(last, "corners_away") - _i(past, "corners_away")
    lead = "home" if h_da - a_da >= 5 else "away" if a_da - h_da >= 5 else "neutral"
    shots_known = _shots_recorded(last)
    if shots_known:
        pressing = lead != "neutral" and (
            (lead == "home" and (h_on >= 1 or (h_sh >= 1 and h_cor - a_cor >= 1)))
            or (lead == "away" and (a_on >= 1 or (a_sh >= 1 and a_cor - h_cor >= 1)))
        )
    else:
        pressing = lead != "neutral" and (
            (lead == "home" and h_cor - a_cor >= 1) or (lead == "away" and a_cor - h_cor >= 1)
        )
    return {
        "window": window,
        "ready": True,
        "minute": minute,
        "home_da": h_da,
        "away_da": a_da,
        "da_lead": abs(h_da - a_da),
        "side": lead,
        "home_shots": h_sh,
        "away_shots": a_sh,
        "home_on": h_on,
        "away_on": a_on,
        "home_corners": h_cor,
        "away_corners": a_cor,
        "pressing": pressing,
        "shots_known": shots_known,
        "label": (
            _tr("intel.pressing")
            if pressing
            else (_tr("intel.no_finish") if lead != "neutral" else _tr("intel.balanced"))
        ),
    }


def _shot_quality(snaps: list[dict]) -> dict:
    if not snaps:
        return {"ready": False}
    last = snaps[-1]
    da_h = max(1, _i(last, "dang_attacks_home"))
    da_a = max(1, _i(last, "dang_attacks_away"))
    on_h, on_a = _i(last, "shot_on_home"), _i(last, "shot_on_away")
    off_h, off_a = _i(last, "shot_off_home"), _i(last, "shot_off_away")
    tot_h, tot_a = on_h + off_h, on_a + off_a
    # False pressure: last 10' DA lead without shots
    minute = _i(last, "minute")
    w = _window_block(snaps, minute, 10)
    shots_known = _shots_recorded(last)
    if shots_known:
        false_home = w["side"] == "home" and w["home_shots"] <= 0 and w["da_lead"] >= 5
        false_away = w["side"] == "away" and w["away_shots"] <= 0 and w["da_lead"] >= 5
        false_label = (
            _tr("intel.false_home")
            if false_home
            else _tr("intel.false_away")
            if false_away
            else _tr("intel.false_none")
        )
    else:
        false_home = (
            w["side"] == "home"
            and w["da_lead"] >= 5
            and int(w.get("home_corners") or 0) - int(w.get("away_corners") or 0) < 1
        )
        false_away = (
            w["side"] == "away"
            and w["da_lead"] >= 5
            and int(w.get("away_corners") or 0) - int(w.get("home_corners") or 0) < 1
        )
        false_label = (
            _tr("intel.false_home_corner")
            if false_home
            else _tr("intel.false_away_corner")
            if false_away
            else _tr("intel.false_no_feed")
        )
    return {
        "ready": True,
        "shots_known": shots_known,
        "home": {
            "on": on_h,
            "off": off_h,
            "total": tot_h,
            "on_ratio": round(100 * on_h / tot_h, 1) if tot_h else 0,
            "per_da": round(tot_h / da_h, 2),
        },
        "away": {
            "on": on_a,
            "off": off_a,
            "total": tot_a,
            "on_ratio": round(100 * on_a / tot_a, 1) if tot_a else 0,
            "per_da": round(tot_a / da_a, 2),
        },
        "false_pressure": {
            "home": false_home,
            "away": false_away,
            "label": false_label,
        },
    }


def _zone_markers(snaps: list[dict]) -> list[dict]:
    """Highlight interesting / avoid / late-surge windows for the DA chart."""
    if len(snaps) < 8:
        return []
    zones: list[dict] = []
    minutes = [int(s.get("minute") or 0) for s in snaps]
    prev_side = "neutral"
    flips = 0
    # Scan every few minutes using the same 8' pressure window
    for minute in range(minutes[0], minutes[-1] + 1, 2):
        w = _window_block(snaps, minute, 8)
        if not w.get("ready"):
            continue
        h = int(w.get("home_da") or 0)
        a = int(w.get("away_da") or 0)
        sh = int(w.get("home_shots") or 0)
        sa = int(w.get("away_shots") or 0)
        side = w.get("side") or "neutral"
        if side != "neutral" and prev_side not in ("neutral", side):
            flips += 1
        if side != "neutral":
            prev_side = side
        shots_known = _shots_recorded(snaps[-1])
        # Oscillating pressure = avoid
        if flips >= 2 and side != "neutral" and abs(h - a) >= 4:
            kind, label = "avoid", _tr("intel.zone_avoid")
            flips = 0
        elif w.get("pressing"):
            if minute >= 60:
                kind, label = "late", _tr("intel.zone_late")
            else:
                kind, label = "interest", _tr("intel.zone_interest")
        elif shots_known and abs(h - a) >= 6 and sh + sa == 0:
            kind, label = "avoid", _tr("intel.zone_false")
        else:
            continue
        if zones and zones[-1]["kind"] == kind and minute - zones[-1]["end"] <= 3:
            zones[-1]["end"] = minute
        else:
            zones.append({"kind": kind, "label": label, "start": max(0, minute - 2), "end": minute})
    return zones[-12:]


def _goal_contexts(snaps: list[dict], events: list[dict]) -> list[dict]:
    goals = [
        e
        for e in (events or [])
        if str(e.get("event_type") or "").lower() in {"goal", "own goal"}
        or "goal" in str(e.get("detail") or "").lower()
    ]
    if not snaps or not goals:
        return []
    out = []
    for g in goals:
        minute = int(g.get("minute") or 0)
        side = (g.get("team_side") or "home").lower()
        before = _snap_at(snaps, minute)
        after = _snap_at(snaps, minute + 8)
        if side == "home":
            scorer_da = _i(after, "dang_attacks_home") - _i(before, "dang_attacks_home")
            other_da = _i(after, "dang_attacks_away") - _i(before, "dang_attacks_away")
            scorer_sh = (
                _i(after, "shot_on_home")
                + _i(after, "shot_off_home")
                - _i(before, "shot_on_home")
                - _i(before, "shot_off_home")
            )
        else:
            scorer_da = _i(after, "dang_attacks_away") - _i(before, "dang_attacks_away")
            other_da = _i(after, "dang_attacks_home") - _i(before, "dang_attacks_home")
            scorer_sh = (
                _i(after, "shot_on_away")
                + _i(after, "shot_off_away")
                - _i(before, "shot_on_away")
                - _i(before, "shot_off_away")
            )
        if scorer_da >= other_da + 3 and scorer_sh >= 1:
            mood, text = "press_on", _tr("intel.goal_press_on")
        elif other_da >= scorer_da + 3:
            mood, text = "concede_press", _tr("intel.goal_concede")
        elif scorer_da <= 2 and other_da <= 2:
            mood, text = "ease", _tr("intel.goal_ease")
        else:
            mood, text = "mixed", _tr("intel.goal_mixed")
        out.append(
            {
                "minute": minute,
                "side": side,
                "player": g.get("player_name") or "",
                "detail": g.get("detail") or g.get("event_type") or "Goal",
                "mood": mood,
                "label": text,
                "scorer_da": scorer_da,
                "other_da": other_da,
                "scorer_shots": scorer_sh,
            }
        )
    return out


def _possession_vs_da(snaps: list[dict]) -> dict:
    if not snaps:
        return {"ready": False}
    last = snaps[-1]
    poss_h = _i(last, "possession_home", 0)
    poss_a = _i(last, "possession_away", 0)
    da_h = _i(last, "dang_attacks_home")
    da_a = _i(last, "dang_attacks_away")
    att_h = _i(last, "attacks_home")
    att_a = _i(last, "attacks_away")
    # Efficiency: DA per possession point / attacks conversion
    return {
        "ready": True,
        "possession": {"home": poss_h, "away": poss_a},
        "attacks": {"home": att_h, "away": att_a},
        "dangerous": {"home": da_h, "away": da_a},
        "da_share_home": round(100 * da_h / max(1, da_h + da_a), 1),
        "poss_without_danger_home": poss_h >= 55 and da_h <= da_a,
        "poss_without_danger_away": poss_a >= 55 and da_a <= da_h,
        "note": (
            _tr("intel.poss_missing")
            if poss_h <= 0 and poss_a <= 0
            else _tr("intel.poss_home")
            if poss_h >= 55 and da_h <= da_a
            else _tr("intel.poss_away")
            if poss_a >= 55 and da_a <= da_h
            else _tr("intel.poss_ok")
        ),
    }


def _checklist(
    snaps: list[dict], analysis: dict, probes: list[dict], status: str | None = None
) -> dict:
    if not snaps:
        return {"ready": False, "items": [], "score": 0}
    last = snaps[-1]
    minute = _i(last, "minute")
    metrics = (analysis or {}).get("metrics") or {}
    h_da = int(metrics.get("home_dang_gain") or 0)
    a_da = int(metrics.get("away_dang_gain") or 0)
    da_lead = int(metrics.get("best_lead") or abs(h_da - a_da))
    sh = int(metrics.get("shot_home_gain") or 0) + int(metrics.get("shot_away_gain") or 0)
    on_window = int(metrics.get("shot_on_home_gain") or 0) + int(metrics.get("shot_on_away_gain") or 0)
    signal = (analysis or {}).get("signal") or "wait"
    shots_known = metrics.get("shots_known")
    if shots_known is False:
        corner_gain = abs(
            int(metrics.get("corner_gain_home") or 0) - int(metrics.get("corner_gain_away") or 0)
        )
        shot_item = {
            "key": "shots",
            "ok": bool(metrics.get("efficient")),
            "label": _tr("intel.check_corners", n=corner_gain),
        }
        on_item = {
            "key": "on",
            "ok": False,
            "neutral": True,
            "label": _tr("intel.false_no_feed"),
        }
    else:
        shot_item = {
            "key": "shots",
            "ok": sh >= 1 or on_window >= 1,
            "label": _tr("intel.check_shots", n=max(sh, on_window)),
        }
        on_item = {
            "key": "on",
            "ok": on_window >= 1,
            "label": _tr("intel.check_on"),
        }
    items = [
        {"key": "min15", "ok": minute >= 15, "label": _tr("intel.check_min15", n=minute)},
        {"key": "da5", "ok": da_lead >= 5 or signal in {"home_pressure", "away_pressure"}, "label": _tr("intel.check_da5", n=da_lead)},
        shot_item,
        on_item,
        {
            "key": "osc",
            "ok": signal != "avoid",
            "label": _tr("intel.check_osc"),
        },
        {
            "key": "cond",
            "ok": any(p.get("status") == "hit" for p in probes),
            "label": _tr("intel.check_cond"),
        },
    ]
    scored = [i for i in items if not i.get("neutral")]
    score = sum(1 for i in scored if i["ok"])
    # A clear push with no finish is not a readable attack, even if other boxes are ticked.
    # A finished match keeps the shape, but it is no longer a decision.
    finished = (status or "").upper() in {"FT", "AET", "PEN"}
    readable = (not finished) and signal in {"home_pressure", "away_pressure"}
    if finished:
        verdict = _tr("intel.verdict_finished")
    elif readable:
        verdict = _tr("intel.verdict_ready")
    else:
        verdict = _tr("intel.verdict_wait")
    return {
        "ready": True,
        "score": score,
        "total": len(scored),
        "pass": readable,
        "items": items,
        "verdict": verdict,
    }


def _corners_timeline(snaps: list[dict]) -> dict:
    labels, home, away, home_d, away_d = [], [], [], [], []
    prev_h = prev_a = 0
    for s in snaps:
        labels.append(_i(s, "minute"))
        h, a = _i(s, "corners_home"), _i(s, "corners_away")
        home.append(h)
        away.append(-a)
        home_d.append(max(0, h - prev_h))
        away_d.append(-max(0, a - prev_a))
        prev_h, prev_a = h, a
    return {
        "labels": labels,
        "cumulative": {"home": home, "away": away},
        "delta": {"home": home_d, "away": away_d},
        "latest": {
            "home": home[-1] if home else 0,
            "away": abs(away[-1]) if away else 0,
        },
    }


def _attacks_series(snaps: list[dict]) -> dict:
    labels, home, away = [], [], []
    for s in snaps:
        labels.append(_i(s, "minute"))
        home.append(_i(s, "attacks_home"))
        away.append(-_i(s, "attacks_away"))
    return {"labels": labels, "home": home, "away": away}


def find_similar_matches(match: dict, limit: int = 4) -> list[dict]:
    """Same league, similar score/elapsed — for Compare shortcut."""
    match_id = match.get("id")
    league = match.get("league_name") or match.get("league")
    elapsed = int(match.get("elapsed") or 0)
    hg = int(match.get("home_goals") or 0)
    ag = int(match.get("away_goals") or 0)
    if not match_id:
        return []
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT m.id, m.elapsed, m.home_goals, m.away_goals, m.status,
                   th.name AS home_name, ta.name AS away_name,
                   lh.name AS league_name
            FROM matches m
            JOIN teams th ON th.id = m.home_team_id
            JOIN teams ta ON ta.id = m.away_team_id
            LEFT JOIN leagues lh ON lh.id = m.league_id
            WHERE m.id <> %s
              AND m.is_demo = 0
              AND (%s IS NULL OR lh.name = %s)
              AND ABS(m.home_goals - %s) + ABS(m.away_goals - %s) <= 2
              AND ABS(COALESCE(m.elapsed,0) - %s) <= 25
            ORDER BY
              ABS(COALESCE(m.elapsed,0) - %s) ASC,
              ABS(m.home_goals - %s) + ABS(m.away_goals - %s) ASC,
              m.id DESC
            LIMIT %s
            """,
            (
                match_id,
                league,
                league,
                hg,
                ag,
                elapsed,
                elapsed,
                hg,
                ag,
                max(1, min(limit, 6)),
            ),
        )
        rows = cur.fetchall()
    return [
        {
            "id": r["id"],
            "home_name": r["home_name"],
            "away_name": r["away_name"],
            "score": f"{r['home_goals']}-{r['away_goals']}",
            "elapsed": r.get("elapsed") or 0,
            "status": r.get("status"),
            "league": r.get("league_name"),
            "compare_url": f"/compare?a={match_id}&b={r['id']}",
        }
        for r in rows
    ]


def build_match_intel(
    match: dict,
    snapshots: list[dict],
    events: list[dict],
    analysis: dict | None = None,
) -> dict:
    snaps = sorted(snapshots or [], key=lambda s: int(s.get("minute") or 0))
    analysis = analysis or analyze_match(snaps, int(match.get("elapsed") or 0))
    minute = int((analysis.get("metrics") or {}).get("minute") or match.get("elapsed") or 0)
    if snaps:
        minute = max(minute, _i(snaps[-1], "minute"))

    windows = {
        str(w): _window_block(snaps, minute, w) for w in (5, 8, 10)
    }
    best = str((analysis.get("metrics") or {}).get("best_window") or 8)
    if best not in windows:
        best = "8"
    primary = windows[best]
    enabled = [c for c in list_conditions(with_hits=False) if c.get("is_enabled")]
    by_id = {c["id"]: c for c in enabled}
    probes = probe_match_conditions(snaps, enabled)
    proximity = []
    for p in probes:
        cond = by_id.get(p.get("condition_id"))
        code = ""
        if cond:
            code = cond.get("code") or short_label(cond.get("name"), cond.get("rules"))
        proximity.append(
            {
                **p,
                "code": code or p.get("label") or short_label(p.get("name"), {}),
                "name": p.get("name") or (cond or {}).get("name"),
            }
        )

    return {
        "minute": minute,
        "pressure": {
            "windows": windows,
            "active": primary,
            "default_window": best,
            "hint": (
                f"{primary.get('label')} · {str(primary.get('side') or '').upper()} "
                f"DA+{primary.get('da_lead', 0)} / Shots "
                f"{primary.get('home_shots', 0)}-{primary.get('away_shots', 0)} (8')"
            ),
        },
        "shot_quality": _shot_quality(snaps),
        "proximity": proximity,
        "zones": _zone_markers(snaps),
        "goal_context": _goal_contexts(snaps, events),
        "corners": _corners_timeline(snaps),
        "attacks_series": _attacks_series(snaps),
        "possession": _possession_vs_da(snaps),
        "checklist": _checklist(snaps, analysis, proximity, match.get("status")),
        # The match page has no similar-match panel, so skip the extra query.
        "similar": [],
        "export": {
            "title": (
                f"{match.get('home_name')} {match.get('home_goals')}-"
                f"{match.get('away_goals')} {match.get('away_name')}"
            ),
            "league": match.get("league_name") or match.get("league") or "",
            "minute": minute,
            "analysis": (analysis or {}).get("title") or "",
            "pressure": primary.get("label"),
            "hits": [p.get("code") or p.get("name") for p in proximity if p.get("status") == "hit"],
            "nears": [p.get("code") or p.get("name") for p in proximity if p.get("status") == "near"],
        },
    }
