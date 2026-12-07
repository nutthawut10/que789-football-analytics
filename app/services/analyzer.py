"""Match shape analysis based on Soccer789 chart-reading guide.

Reference: https://docs.soccer789.com/basicchart.md
Titles follow active UI locale (English default).
"""

from __future__ import annotations

from app.i18n import translate


def _tr(key: str, **kwargs) -> str:
    try:
        return translate(key, None, **kwargs)
    except Exception:
        return translate(key, "en", **kwargs)


def analyze_match(snapshots: list[dict], elapsed: int) -> dict:
    if not snapshots:
        return {
            "ready": False,
            "signal": "wait",
            "title_key": "analysis.wait_data",
            "title": _tr("analysis.wait_data"),
            "level": "neutral",
            "bullets": [],
            "metrics": {},
        }

    snaps = sorted(snapshots, key=lambda s: s["minute"])
    last = snaps[-1]
    minute = max(elapsed, last["minute"])

    window = 8
    past = _find_near(snaps, max(0, minute - window))
    dang_home = last["dang_attacks_home"]
    dang_away = last["dang_attacks_away"]
    diff_now = dang_home - dang_away
    diff_past = past["dang_attacks_home"] - past["dang_attacks_away"]
    diff_delta = diff_now - diff_past

    home_dang_gain = dang_home - past["dang_attacks_home"]
    away_dang_gain = dang_away - past["dang_attacks_away"]

    shot_on_home = last["shot_on_home"]
    shot_on_away = last["shot_on_away"]
    shot_off_home = last["shot_off_home"]
    shot_off_away = last["shot_off_away"]
    shot_home_gain = (shot_on_home + shot_off_home) - (
        past["shot_on_home"] + past["shot_off_home"]
    )
    shot_away_gain = (shot_on_away + shot_off_away) - (
        past["shot_on_away"] + past["shot_off_away"]
    )

    corners_home = last["corners_home"]
    corners_away = last["corners_away"]

    metrics = {
        "minute": minute,
        "window": window,
        "dang_home": dang_home,
        "dang_away": dang_away,
        "diff_now": diff_now,
        "diff_delta": diff_delta,
        "home_dang_gain": home_dang_gain,
        "away_dang_gain": away_dang_gain,
        "shot_on_home": shot_on_home,
        "shot_on_away": shot_on_away,
        "shot_home_gain": shot_home_gain,
        "shot_away_gain": shot_away_gain,
        "corners_home": corners_home,
        "corners_away": corners_away,
        "possession_home": last.get("possession_home", 50),
        "possession_away": last.get("possession_away", 50),
    }

    if minute < 15:
        return {
            "ready": False,
            "signal": "wait",
            "title_key": "analysis.wait_15",
            "title": _tr("analysis.wait_15"),
            "level": "warning",
            "bullets": [
                f"minute {minute}",
                "Watch DA + shots in the last 5–10′ after minute 15",
            ],
            "metrics": metrics,
        }

    recent_diffs = [
        s["dang_attacks_home"] - s["dang_attacks_away"]
        for s in snaps
        if s["minute"] >= max(0, minute - 15)
    ]
    direction_changes = _count_direction_changes(recent_diffs)

    clear_home = home_dang_gain - away_dang_gain >= 5
    clear_away = away_dang_gain - home_dang_gain >= 5
    home_efficient = shot_home_gain >= 2 or (
        shot_on_home >= shot_on_away + 2 and home_dang_gain >= away_dang_gain
    )
    away_efficient = shot_away_gain >= 2 or (
        shot_on_away >= shot_on_home + 2 and away_dang_gain >= home_dang_gain
    )

    if direction_changes >= 3 and abs(diff_delta) < 5:
        signal, key, level = "avoid", "analysis.oscillate", "danger"
        bullets = [
            "Diff line flips often in the last 15′",
            f"Diff change {diff_delta:+d} in {window}′",
        ]
    elif clear_home and home_efficient:
        signal, key, level = "home_pressure", "analysis.home_press", "success"
        bullets = [
            f"Home DA +{home_dang_gain} vs Away +{away_dang_gain} ({window}′)",
            f"Shots window: Home +{shot_home_gain} / Away +{shot_away_gain}",
        ]
    elif clear_away and away_efficient:
        signal, key, level = "away_pressure", "analysis.away_press", "success"
        bullets = [
            f"Away DA +{away_dang_gain} vs Home +{home_dang_gain} ({window}′)",
            f"Shots window: Away +{shot_away_gain} / Home +{shot_home_gain}",
        ]
    elif clear_home and not home_efficient:
        signal, key, level = "home_wasteful", "analysis.home_false", "warning"
        bullets = [
            "Clear pressure but finishing is weak",
            f"Corners {corners_home}-{corners_away} | On target {shot_on_home}-{shot_on_away}",
        ]
    elif clear_away and not away_efficient:
        signal, key, level = "away_wasteful", "analysis.away_false", "warning"
        bullets = [
            "Clear pressure but finishing is weak",
            f"Corners {corners_home}-{corners_away} | On target {shot_on_home}-{shot_on_away}",
        ]
    else:
        signal, key, level = "balanced", "analysis.balanced", "neutral"
        bullets = [
            f"DA delta in {window}′ = {diff_delta:+d} (need ±5)",
            f"Possession {last.get('possession_home', 50)}% - {last.get('possession_away', 50)}%",
        ]

    return {
        "ready": True,
        "signal": signal,
        "title_key": key,
        "title": _tr(key),
        "level": level,
        "bullets": bullets,
        "metrics": metrics,
    }


def _find_near(snaps: list[dict], target_minute: int) -> dict:
    best = snaps[0]
    best_gap = abs(best["minute"] - target_minute)
    for s in snaps:
        gap = abs(s["minute"] - target_minute)
        if gap < best_gap:
            best = s
            best_gap = gap
    return best


def _count_direction_changes(values: list[int]) -> int:
    if len(values) < 3:
        return 0
    changes = 0
    prev_dir = 0
    for i in range(1, len(values)):
        delta = values[i] - values[i - 1]
        direction = 1 if delta > 0 else -1 if delta < 0 else 0
        if direction and prev_dir and direction != prev_dir:
            changes += 1
        if direction:
            prev_dir = direction
    return changes
