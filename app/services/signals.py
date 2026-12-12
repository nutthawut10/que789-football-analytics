"""Half-period KPIs + pressure signal timeline from snapshots."""

from __future__ import annotations

from app.i18n import translate


def _tr(key: str, **kwargs) -> str:
    try:
        return translate(key, None, **kwargs)
    except Exception:
        return translate(key, "en", **kwargs)


def _snap_at_or_before(snaps: list[dict], minute: int) -> dict | None:
    """Last snapshot at or before minute. The list is ordered by minute."""
    if not snaps:
        return None
    lo = 0
    hi = len(snaps) - 1
    best = snaps[0]
    while lo <= hi:
        mid = (lo + hi) // 2
        if int(snaps[mid].get("minute") or 0) <= minute:
            best = snaps[mid]
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _delta(a: dict | None, b: dict | None, key: str) -> int:
    if not a or not b:
        return 0
    return int(b.get(key) or 0) - int(a.get(key) or 0)


def _period_block(snaps: list[dict], start: int, end: int, label: str) -> dict:
    snaps = sorted(snaps, key=lambda s: int(s.get("minute") or 0))
    start_s = _snap_at_or_before(snaps, start)
    end_s = _snap_at_or_before(snaps, end)
    if not end_s:
        return {"label": label, "ready": False}
    base = start_s if start > 0 else {
        "dang_attacks_home": 0,
        "dang_attacks_away": 0,
        "shot_on_home": 0,
        "shot_on_away": 0,
        "shot_off_home": 0,
        "shot_off_away": 0,
        "corners_home": 0,
        "corners_away": 0,
        "possession_home": 50,
        "possession_away": 50,
        "home_goals": 0,
        "away_goals": 0,
        "minute": 0,
    }
    # For 1H starting at 0, use zeros as base when first snap is already mid-period
    if start == 0 and start_s and int(start_s.get("minute") or 0) > 0:
        # approximate: use first snap as near-start if minute small
        if int(start_s.get("minute") or 0) <= 3:
            base = {
                **{k: 0 for k in (
                    "dang_attacks_home", "dang_attacks_away",
                    "shot_on_home", "shot_on_away",
                    "shot_off_home", "shot_off_away",
                    "corners_home", "corners_away",
                    "home_goals", "away_goals",
                )},
                "possession_home": start_s.get("possession_home", 50),
                "possession_away": start_s.get("possession_away", 50),
                "minute": 0,
            }

    da_h = _delta(base, end_s, "dang_attacks_home")
    da_a = _delta(base, end_s, "dang_attacks_away")
    on_h = _delta(base, end_s, "shot_on_home")
    on_a = _delta(base, end_s, "shot_on_away")
    off_h = _delta(base, end_s, "shot_off_home")
    off_a = _delta(base, end_s, "shot_off_away")
    cor_h = _delta(base, end_s, "corners_home")
    cor_a = _delta(base, end_s, "corners_away")
    return {
        "label": label,
        "ready": True,
        "from_minute": start,
        "to_minute": int(end_s.get("minute") or end),
        "dang_attacks_home": max(0, da_h),
        "dang_attacks_away": max(0, da_a),
        "dang_diff": da_h - da_a,
        "shot_on_home": max(0, on_h),
        "shot_on_away": max(0, on_a),
        "shot_off_home": max(0, off_h),
        "shot_off_away": max(0, off_a),
        "shots_home": max(0, on_h + off_h),
        "shots_away": max(0, on_a + off_a),
        "corners_home": max(0, cor_h),
        "corners_away": max(0, cor_a),
        "possession_home": int(end_s.get("possession_home") or 50),
        "possession_away": int(end_s.get("possession_away") or 50),
        "goals_home": max(0, _delta(base, end_s, "home_goals")),
        "goals_away": max(0, _delta(base, end_s, "away_goals")),
    }


def half_periods(snapshots: list[dict], status: str | None = None) -> dict:
    snaps = sorted(snapshots or [], key=lambda s: int(s.get("minute") or 0))
    if not snaps:
        return {"first_half": {"label": "1H", "ready": False}, "second_half": {"label": "2H", "ready": False}}
    max_min = int(snaps[-1].get("minute") or 0)
    # 46'–50' during the first half is stoppage, not the second half.
    if (status or "").upper() in {"1H", "HT"}:
        return {
            "first_half": _period_block(snaps, 0, max_min, "1H"),
            "second_half": {"label": "2H", "ready": False},
        }
    first = _period_block(snaps, 0, min(45, max_min), "1H")
    second = (
        _period_block(snaps, 45, max_min, "2H")
        if max_min > 45
        else {"label": "2H", "ready": False}
    )
    return {"first_half": first, "second_half": second}


def signal_timeline(
    snapshots: list[dict],
    *,
    window: int = 8,
    min_minute: int = 15,
    min_dang_diff: int = 5,
    min_shot_gain: int = 1,
    cooldown: int = 5,
) -> list[dict]:
    """Scan snapshots and emit Soccer789-style pressure moments."""
    snaps = sorted(snapshots or [], key=lambda s: int(s.get("minute") or 0))
    if len(snaps) < 3:
        return []

    shots_known = any(
        int(s.get("shot_on_home") or 0)
        + int(s.get("shot_on_away") or 0)
        + int(s.get("shot_off_home") or 0)
        + int(s.get("shot_off_away") or 0)
        > 0
        for s in snaps
    )
    out: list[dict] = []
    last_emit = -999
    for s in snaps:
        minute = int(s.get("minute") or 0)
        if minute < min_minute:
            continue
        if minute - last_emit < cooldown:
            continue
        past = _snap_at_or_before(snaps, max(0, minute - window))
        if not past:
            continue
        home_gain = int(s["dang_attacks_home"]) - int(past["dang_attacks_home"])
        away_gain = int(s["dang_attacks_away"]) - int(past["dang_attacks_away"])
        shot_h = (int(s["shot_on_home"]) + int(s["shot_off_home"])) - (
            int(past["shot_on_home"]) + int(past["shot_off_home"])
        )
        shot_a = (int(s["shot_on_away"]) + int(s["shot_off_away"])) - (
            int(past["shot_on_away"]) + int(past["shot_off_away"])
        )
        cor_h = int(s.get("corners_home") or 0) - int(past.get("corners_home") or 0)
        cor_a = int(s.get("corners_away") or 0) - int(past.get("corners_away") or 0)
        on_h = int(s.get("shot_on_home") or 0) - int(past.get("shot_on_home") or 0)
        on_a = int(s.get("shot_on_away") or 0) - int(past.get("shot_on_away") or 0)
        home_lead = home_gain - away_gain
        away_lead = away_gain - home_gain

        def _finished(shot: int, on_target: int, cor_lead: int) -> bool:
            if not shots_known:
                return cor_lead >= 1
            if min_shot_gain <= 0:
                return True
            return on_target >= 1 or (shot >= min_shot_gain and cor_lead >= 1)

        side = None
        dang_lead = 0
        shot_gain = 0
        if home_lead >= min_dang_diff and _finished(shot_h, on_h, cor_h - cor_a):
            side, dang_lead, shot_gain = "home", home_lead, shot_h
        elif away_lead >= min_dang_diff and _finished(shot_a, on_a, cor_a - cor_h):
            side, dang_lead, shot_gain = "away", away_lead, shot_a
        if not side:
            continue
        out.append(
            {
                "minute": minute,
                "side": side,
                "window": window,
                "dang_lead": dang_lead,
                "shot_gain": shot_gain,
                "title": _tr(
                    "match.signal_press",
                    side=_tr("analysis.side_home") if side == "home" else _tr("analysis.side_away"),
                )
                + f" @{minute}'",
                "score": f"{s.get('home_goals', 0)}-{s.get('away_goals', 0)}",
            }
        )
        last_emit = minute
    return out


def chart_quality(source: str | None, snapshot_count: int, event_count: int) -> dict:
    src = (source or "").lower() or "unknown"
    if src in {"api-football", "api"}:
        level, label = "good", "API stats"
    elif src in {"fotmob", "fotmob-fallback"}:
        level, label = "ok", "FotMob fallback"
    elif src in {"events"}:
        level, label = "synth", _tr("quality.from_events")
    elif src in {"cache", "same-minute", "deferred", "budget"}:
        level, label = "cache", "cache / deferred"
    elif snapshot_count >= 10:
        level, label = "ok", _tr("quality.has_series")
    elif snapshot_count > 0:
        level, label = "thin", _tr("quality.thin")
    else:
        level, label = "empty", _tr("quality.empty")
    return {
        "source": src or "unknown",
        "level": level,
        "label": label,
        "snapshot_count": snapshot_count,
        "event_count": event_count,
    }
