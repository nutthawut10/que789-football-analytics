"""Match shape analysis based on the Soccer789 basic-chart guide.

Reference: https://docs.soccer789.com/basicchart.md

Rules encoded from that guide:
- Ignore the opening 15 minutes (teams are still settling).
- A clear attack is a Dangerous Attack gain gap of at least 5
  inside a 5–10 minute window.
- A push with no shot on target (and no shot + corner support) is a
  false press — do not treat it as a readable attack.
- If the feed has recorded no shots at all, use a corner gain in the
  same window as the finish check instead of calling every push wasteful.
- If both sides gain DA but only one side is finishing, read the
  finishing side (example 1).
- A ~10-attack burst in ~4 minutes that reverses the previous 10
  minutes is a shape flip: cash out the old read (example 2).
- Two or more reversals of a ≥5 gap inside the last ~24 minutes is an
  oscillating, hard-to-call game (examples 5 and 6).
- Home DA is the positive axis, away DA the negative axis, Diff is
  home minus away. That drawing lives in the chart payload.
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
        return _result(False, "wait", "analysis.wait_data", "neutral", [], {})

    snaps = sorted(snapshots, key=lambda s: int(s.get("minute") or 0))
    data_minute = int(snaps[-1].get("minute") or 0)
    minute = int(elapsed or 0) or data_minute
    if minute > data_minute:
        minute = data_minute
    snaps = [s for s in snaps if int(s.get("minute") or 0) <= minute] or snaps
    last = snaps[-1]

    w5 = _window_gains(snaps, minute, 5)
    w8 = _window_gains(snaps, minute, 8)
    w10 = _window_gains(snaps, minute, 10)
    w20 = _window_gains(snaps, minute, 20)
    primary = w8

    metrics = {
        "minute": minute,
        "window": 8,
        "dang_home": int(last.get("dang_attacks_home") or 0),
        "dang_away": int(last.get("dang_attacks_away") or 0),
        "diff_now": int(last.get("dang_attacks_home") or 0) - int(last.get("dang_attacks_away") or 0),
        "diff_delta": primary["lead_home"],
        "home_dang_gain": primary["home_dang"],
        "away_dang_gain": primary["away_dang"],
        "shot_on_home": int(last.get("shot_on_home") or 0),
        "shot_on_away": int(last.get("shot_on_away") or 0),
        "shot_home_gain": primary["shot_home"],
        "shot_away_gain": primary["shot_away"],
        "shot_on_home_gain": primary["shot_on_home"],
        "shot_on_away_gain": primary["shot_on_away"],
        "corners_home": int(last.get("corners_home") or 0),
        "corners_away": int(last.get("corners_away") or 0),
        "possession_home": last.get("possession_home", 50),
        "possession_away": last.get("possession_away", 50),
        "lead_5": w5["lead_home"],
        "lead_8": w8["lead_home"],
        "lead_10": w10["lead_home"],
        "lead_20": w20["lead_home"],
        "best_lead": 0,
        "best_side": "",
        "best_window": 8,
        "efficient": False,
        "oscillating": False,
        "shape_flip": False,
        "cash_out_side": "",
        "shots_known": _shots_recorded(last),
        "corner_gain_home": primary["cor_home"],
        "corner_gain_away": primary["cor_away"],
    }

    if minute < 15:
        return _result(
            False,
            "wait",
            "analysis.wait_15",
            "warning",
            [
                _tr("analysis.b_minute", minute=minute),
                _tr("analysis.b_wait"),
            ],
            metrics,
        )

    oscillating = _is_oscillating(snaps, minute)
    metrics["oscillating"] = oscillating
    if oscillating:
        return _result(
            True,
            "avoid",
            "analysis.oscillate",
            "danger",
            [
                _tr("analysis.b_osc_1"),
                _tr("analysis.b_osc_2"),
            ],
            metrics,
        )

    flip = _shape_flip(snaps, minute)
    if flip:
        metrics["shape_flip"] = True
        metrics["cash_out_side"] = "away" if flip == "home" else "home"
        burst = _window_gains(snaps, minute, 4)
        new_side = _tr("analysis.side_home") if flip == "home" else _tr("analysis.side_away")
        old_side = _tr("analysis.side_away") if flip == "home" else _tr("analysis.side_home")
        return _result(
            True,
            "avoid",
            "analysis.shape_flip",
            "warning",
            [
                _tr(
                    "analysis.b_flip_burst",
                    side=new_side,
                    dang=burst["home_dang"] if flip == "home" else burst["away_dang"],
                ),
                _tr("analysis.b_flip_cash", side=old_side),
            ],
            metrics,
        )

    clear = _clearest(w5, w8, w10)
    if clear:
        window_g, side, lead = clear
        metrics["best_lead"] = lead
        metrics["best_side"] = side
        metrics["best_window"] = window_g["window"]
        metrics["corner_gain_home"] = window_g["cor_home"]
        metrics["corner_gain_away"] = window_g["cor_away"]
        shots_known = _shots_recorded(last)
        metrics["shots_known"] = shots_known
        efficient = _efficient(window_g, side) if shots_known else _corner_support(window_g, side)
        metrics["efficient"] = efficient
        home_gain = window_g["home_dang"]
        away_gain = window_g["away_dang"]
        span = window_g["window"]
        finish_line = (
            _tr(
                "analysis.b_on",
                home=window_g["shot_on_home"],
                away=window_g["shot_on_away"],
            )
            if shots_known
            else _tr(
                "analysis.b_corner_gain",
                span=span,
                home=window_g["cor_home"],
                away=window_g["cor_away"],
            )
        )
        miss_line = _tr("analysis.b_miss_shot") if shots_known else _tr("analysis.b_miss_corner")
        if shots_known:
            totals_line = _tr(
                "analysis.b_totals",
                ch=metrics["corners_home"],
                ca=metrics["corners_away"],
                oh=metrics["shot_on_home"],
                oa=metrics["shot_on_away"],
            )
        else:
            totals_line = _tr(
                "analysis.b_corners_only",
                ch=metrics["corners_home"],
                ca=metrics["corners_away"],
            )
        press_key = "analysis.home_press" if shots_known else "analysis.home_corners"
        away_key = "analysis.away_press" if shots_known else "analysis.away_corners"
        if side == "home" and efficient:
            return _result(
                True,
                "home_pressure",
                press_key,
                "success",
                [
                    _tr(
                        "analysis.b_da",
                        side=_tr("analysis.side_home"),
                        gain=home_gain,
                        other=_tr("analysis.side_away"),
                        other_gain=away_gain,
                        span=span,
                    ),
                    finish_line,
                ],
                metrics,
            )
        if side == "away" and efficient:
            return _result(
                True,
                "away_pressure",
                away_key,
                "success",
                [
                    _tr(
                        "analysis.b_da",
                        side=_tr("analysis.side_away"),
                        gain=away_gain,
                        other=_tr("analysis.side_home"),
                        other_gain=home_gain,
                        span=span,
                    ),
                    finish_line,
                ],
                metrics,
            )
        if side == "home":
            return _result(
                True,
                "home_wasteful",
                "analysis.home_false",
                "warning",
                [
                    miss_line,
                    totals_line,
                ],
                metrics,
            )
        return _result(
            True,
            "away_wasteful",
            "analysis.away_false",
            "warning",
            [
                miss_line,
                totals_line,
            ],
            metrics,
        )

    # Example 1: both sides attack, Diff stays flat, only one side shoots.
    finisher = _lone_finisher(w10)
    if finisher:
        metrics["best_side"] = finisher
        metrics["best_window"] = 10
        metrics["efficient"] = True
        if finisher == "home":
            return _result(
                True,
                "home_pressure",
                "analysis.finish_home",
                "success",
                [
                    _tr("analysis.b_level", home=w10["home_dang"], away=w10["away_dang"]),
                    _tr("analysis.b_only_home", n=w10["shot_on_home"]),
                ],
                metrics,
            )
        return _result(
            True,
            "away_pressure",
            "analysis.finish_away",
            "success",
            [
                _tr("analysis.b_level", home=w10["home_dang"], away=w10["away_dang"]),
                _tr("analysis.b_only_away", n=w10["shot_on_away"]),
            ],
            metrics,
        )

    return _result(
        True,
        "balanced",
        "analysis.balanced",
        "neutral",
        [
            _tr(
                "analysis.b_gap",
                w5=w5["lead_home"],
                w8=w8["lead_home"],
                w10=w10["lead_home"],
            ),
            _possession_line(last),
        ],
        metrics,
    )


def _result(ready: bool, signal: str, key: str, level: str, bullets: list[str], metrics: dict) -> dict:
    return {
        "ready": ready,
        "signal": signal,
        "title_key": key,
        "title": _tr(key),
        "level": level,
        "bullets": bullets,
        "metrics": metrics,
    }


def _snap_at_or_before(snaps: list[dict], minute: int) -> dict:
    """Last snapshot at or before minute. The list is ordered by minute."""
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


def _gain(last: dict, past: dict, key: str) -> int:
    return int(last.get(key) or 0) - int(past.get(key) or 0)


def _window_gains(snaps: list[dict], minute: int, window: int) -> dict:
    last = _snap_at_or_before(snaps, minute)
    past = _snap_at_or_before(snaps, max(0, minute - window))
    home_dang = _gain(last, past, "dang_attacks_home")
    away_dang = _gain(last, past, "dang_attacks_away")
    on_h = _gain(last, past, "shot_on_home")
    on_a = _gain(last, past, "shot_on_away")
    off_h = _gain(last, past, "shot_off_home")
    off_a = _gain(last, past, "shot_off_away")
    cor_h = _gain(last, past, "corners_home")
    cor_a = _gain(last, past, "corners_away")
    return {
        "window": window,
        "home_dang": home_dang,
        "away_dang": away_dang,
        "lead_home": home_dang - away_dang,
        "shot_on_home": on_h,
        "shot_on_away": on_a,
        "shot_off_home": off_h,
        "shot_off_away": off_a,
        "shot_home": on_h + off_h,
        "shot_away": on_a + off_a,
        "cor_home": cor_h,
        "cor_away": cor_a,
    }


def _possession_line(last: dict) -> str:
    home = int(last.get("possession_home") or 0)
    away = int(last.get("possession_away") or 0)
    if home <= 0 and away <= 0:
        return _tr("analysis.b_poss_missing")
    return _tr("analysis.b_poss", home=home, away=away)


def _shots_recorded(last: dict) -> bool:
    keys = ("shot_on_home", "shot_on_away", "shot_off_home", "shot_off_away")
    return any(int(last.get(key) or 0) > 0 for key in keys)


def _corner_support(gains: dict, side: str) -> bool:
    """Used only when the feed has no shot counts at all."""
    if side == "home":
        return gains["cor_home"] - gains["cor_away"] >= 1
    return gains["cor_away"] - gains["cor_home"] >= 1


def _efficient(gains: dict, side: str) -> bool:
    """On-target in the same window, or a shot plus a corner lead."""
    if side == "home":
        on = gains["shot_on_home"]
        shots = gains["shot_home"]
        cor_lead = gains["cor_home"] - gains["cor_away"]
    else:
        on = gains["shot_on_away"]
        shots = gains["shot_away"]
        cor_lead = gains["cor_away"] - gains["cor_home"]
    if on >= 1:
        return True
    return shots >= 1 and cor_lead >= 1


def _clearest(w5: dict, w8: dict, w10: dict) -> tuple[dict, str, int] | None:
    """Largest ≥5 DA gap among the 5, 8 and 10 minute windows."""
    best: tuple[dict, str, int] | None = None
    for gains in (w5, w8, w10):
        for side, lead in (
            ("home", gains["lead_home"]),
            ("away", -gains["lead_home"]),
        ):
            if lead < 5:
                continue
            if best is None or lead > best[2]:
                best = (gains, side, lead)
    return best


def _lone_finisher(gains: dict) -> str | None:
    if abs(gains["lead_home"]) >= 5:
        return None
    home_only = gains["shot_on_home"] >= 1 and gains["shot_away"] <= 0
    away_only = gains["shot_on_away"] >= 1 and gains["shot_home"] <= 0
    if home_only and not away_only:
        return "home"
    if away_only and not home_only:
        return "away"
    return None


def _is_oscillating(snaps: list[dict], minute: int) -> bool:
    """Two or more ≥5 reversals across 4′ legs in the last 24′."""
    if minute < 23:
        return False
    directions: list[int] = []
    end = minute
    floor = max(15, minute - 24)
    while end - 4 >= floor and len(directions) < 6:
        gains = _window_gains(snaps, end, 4)
        lead = gains["lead_home"]
        if lead >= 5:
            directions.append(1)
        elif lead <= -5:
            directions.append(-1)
        end -= 4
    if len(directions) < 3:
        return False
    flips = sum(
        1 for i in range(1, len(directions)) if directions[i] != directions[i - 1]
    )
    return flips >= 2


def _shape_flip(snaps: list[dict], minute: int) -> str | None:
    """Example 2: about 10 DA inside 4′ against the previous 10′ leader.

    Returns the side that just surged, so the previous side should be cashed out.
    """
    if minute < 20:
        return None
    burst = _window_gains(snaps, minute, 4)
    prior = _window_gains(snaps, minute - 4, 10)
    if burst["lead_home"] >= 8 and prior["lead_home"] <= -5:
        return "home"
    if burst["lead_home"] <= -8 and prior["lead_home"] >= 5:
        return "away"
    return None
