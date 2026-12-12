"""Forward-test alert conditions against REAL historical snapshots.

Only uses API/FotMob tracked stats (corners / shots off / D.Att).
Synthetic event-based samples are excluded and purged on prepare.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timedelta

from app.db import db_cursor
from app.i18n import translate
from app.timeutil import app_tz, now as app_now
from app.services.analyzer import analyze_match
from app.services.conditions import (
    _match_condition,
    _parse_rules,
    build_window_analysis,
    get_condition,
    list_conditions,
)
from app.services.soccer789_pack import pack_label, resolve_code
from app.services.sync import _names_match, _replace_snapshot_series


def _build_analysis_at(
    snapshots: list[dict],
    minute: int,
    window: int,
    base_cache: dict | None = None,
) -> dict:
    """Analysis at historical minute — same builder as live window probes."""
    base = None
    if base_cache is not None:
        base = base_cache.get(minute)
        if base is None:
            base = analyze_match(snapshots, minute)
            base_cache[minute] = base
    return build_window_analysis(snapshots, minute, window, base)


def _outcome(side: str, home_goals: int, away_goals: int) -> str:
    if home_goals == away_goals:
        return "draw"
    home_win = home_goals > away_goals
    if side == "home":
        return "win" if home_win else "lose"
    return "win" if not home_win else "lose"


def _goal_delta(side: str, at_home: int, at_away: int, fin_home: int, fin_away: int) -> int:
    if side == "home":
        return (fin_home - at_home) - (fin_away - at_away)
    return (fin_away - at_away) - (fin_home - at_home)


def _is_real_snapshots(snapshots: list[dict]) -> bool:
    """Reject event-synthesized series (no corners / no shots off)."""
    if len(snapshots) < 12:
        return False
    max_cor = max(int(s["corners_home"]) + int(s["corners_away"]) for s in snapshots)
    max_soff = max(int(s["shot_off_home"]) + int(s["shot_off_away"]) for s in snapshots)
    max_da = max(
        int(s["dang_attacks_home"]) + int(s["dang_attacks_away"]) for s in snapshots
    )
    return max_da >= 8 and (max_cor > 0 or max_soff > 0)


def _list_real_test_matches(limit_matches: int | None = None) -> list[dict]:
    """Finished matches with real API/FotMob minute stats only.

    Requires last snapshot score to match the finished match score so
    wrongly-attached legacy series cannot enter the simulation.

    limit_matches=None/0 → every eligible match (no SQL LIMIT).
    """
    sql = """
        SELECT m.id, m.home_goals, m.away_goals, m.elapsed, m.status,
               m.finished_at, m.kickoff_at, m.last_synced_at,
               th.name AS home_name, ta.name AS away_name,
               lh.name AS league_name,
               agg.snaps, agg.max_cor, agg.max_soff, agg.max_da
        FROM matches m
        JOIN teams th ON th.id = m.home_team_id
        JOIN teams ta ON ta.id = m.away_team_id
        LEFT JOIN leagues lh ON lh.id = m.league_id
        JOIN (
          SELECT match_id,
                 COUNT(*) AS snaps,
                 MAX(corners_home + corners_away) AS max_cor,
                 MAX(shot_off_home + shot_off_away) AS max_soff,
                 MAX(dang_attacks_home + dang_attacks_away) AS max_da
          FROM match_snapshots
          GROUP BY match_id
        ) agg ON agg.match_id = m.id
        JOIN match_snapshots last_s ON last_s.id = (
          SELECT s2.id FROM match_snapshots s2
          WHERE s2.match_id = m.id
          ORDER BY s2.minute DESC, s2.id DESC
          LIMIT 1
        )
        WHERE m.is_demo=0
          AND m.status IN ('FT','AET','PEN')
          AND (m.archive_note IS NULL OR m.archive_note NOT LIKE 'forward-sample%%')
          AND agg.snaps >= 12
          AND agg.max_da >= 8
          AND (agg.max_cor > 0 OR agg.max_soff > 0)
          AND last_s.home_goals = m.home_goals
          AND last_s.away_goals = m.away_goals
        ORDER BY COALESCE(m.finished_at, m.last_synced_at) DESC, m.id DESC
    """
    with db_cursor() as cur:
        if limit_matches and int(limit_matches) > 0:
            cur.execute(sql + " LIMIT %s", (int(limit_matches),))
        else:
            cur.execute(sql)
        return cur.fetchall()


def purge_score_mismatched_snapshots() -> dict:
    """Delete snapshot series whose final minute score ≠ finished match score.

    Usually caused by loose tb_data name matching attaching the wrong game.
    """
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT m.id
            FROM matches m
            JOIN match_snapshots last_s ON last_s.id = (
              SELECT s2.id FROM match_snapshots s2
              WHERE s2.match_id = m.id
              ORDER BY s2.minute DESC, s2.id DESC
              LIMIT 1
            )
            WHERE m.is_demo=0
              AND m.status IN ('FT','AET','PEN')
              AND (
                last_s.home_goals <> m.home_goals
                OR last_s.away_goals <> m.away_goals
              )
            """
        )
        ids = [int(r["id"]) for r in cur.fetchall()]

    deleted_snaps = 0
    if ids:
        placeholders = ",".join(["%s"] * len(ids))
        with db_cursor(commit=True) as cur:
            cur.execute(
                f"DELETE FROM match_snapshots WHERE match_id IN ({placeholders})",
                ids,
            )
            deleted_snaps = int(cur.rowcount or 0)
            cur.execute(
                f"""
                UPDATE matches
                SET archive_note = 'snapshot-score-mismatch'
                WHERE id IN ({placeholders})
                """,
                ids,
            )
    return {"matches": len(ids), "snapshots_deleted": deleted_snaps}


def _match_date_key(match: dict) -> str | None:
    """YYYY-MM-DD in app timezone for period charts."""
    raw = match.get("finished_at") or match.get("kickoff_at") or match.get("last_synced_at")
    if not raw:
        return None
    if isinstance(raw, datetime):
        dt = raw
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=app_tz())
        else:
            dt = dt.astimezone(app_tz())
        return dt.strftime("%Y-%m-%d")
    text = str(raw)
    return text[:10] if len(text) >= 10 else None


def _period_bucket_key(day_key: str | None, grain: str) -> str:
    if not day_key or len(day_key) < 4:
        return translate("lab.unspecified")
    if grain == "year":
        return day_key[:4]
    if grain == "month":
        return day_key[:7]  # YYYY-MM
    return day_key[:10]  # YYYY-MM-DD


def _build_period_bins(signals: list[dict], grain: str) -> dict:
    """Aggregate W/D/L + win rate by calendar day / month / year."""
    buckets: OrderedDict[str, dict] = OrderedDict()
    for sig in signals:
        key = _period_bucket_key(sig.get("match_date"), grain)
        bucket = buckets.setdefault(
            key, {"wins": 0, "draws": 0, "losses": 0, "signals": 0}
        )
        bucket["signals"] += 1
        if sig["result"] == "win":
            bucket["wins"] += 1
        elif sig["result"] == "lose":
            bucket["losses"] += 1
        else:
            bucket["draws"] += 1

    labels = list(buckets.keys())
    wins = [buckets[k]["wins"] for k in labels]
    draws = [buckets[k]["draws"] for k in labels]
    losses = [buckets[k]["losses"] for k in labels]
    counts = [buckets[k]["signals"] for k in labels]
    win_rates = []
    no_lose_rates = []
    for k in labels:
        b = buckets[k]
        decided = b["wins"] + b["losses"]
        total = b["signals"]
        win_rates.append(round((b["wins"] / decided) * 100, 1) if decided else None)
        no_lose_rates.append(
            round(((b["wins"] + b["draws"]) / total) * 100, 1) if total else None
        )
    return {
        "labels": labels,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "signals": counts,
        "win_rate": win_rates,
        "no_lose_rate": no_lose_rates,
    }


def purge_synthetic_samples() -> int:
    """Remove event-synthesized forward-sample matches."""
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            DELETE FROM matches
            WHERE archive_note = 'forward-sample'
               OR archive_note LIKE 'forward-sample%%'
            """
        )
        return int(cur.rowcount or 0)


def _parse_loose_date(raw) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw
    if hasattr(raw, "year") and hasattr(raw, "month") and hasattr(raw, "day"):
        try:
            return datetime(int(raw.year), int(raw.month), int(raw.day))
        except (TypeError, ValueError):
            return None
    text = str(raw).strip()
    if not text or text in {"0", "0000-00-00"}:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text[:10] if fmt != "%Y%m%d" else text[:8], fmt)
        except ValueError:
            continue
    return None


def _match_calendar_day(match: dict):
    for key in ("kickoff_at", "finished_at", "last_synced_at"):
        parsed = _parse_loose_date(match.get(key))
        if parsed:
            return parsed.date()
    return None


def rebuild_snapshots_from_tb_data(
    *,
    since_days: int | None = None,
    max_matches: int | None = None,
) -> dict:
    """Merge real minute rows from tb_data into match_snapshots."""
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT m.id, m.status, m.home_goals, m.away_goals,
                   m.kickoff_at, m.finished_at, m.last_synced_at,
                   th.name AS home_name, ta.name AS away_name,
                   (SELECT COUNT(*) FROM match_snapshots s WHERE s.match_id=m.id) AS snaps
            FROM matches m
            JOIN teams th ON th.id = m.home_team_id
            JOIN teams ta ON ta.id = m.away_team_id
            WHERE m.is_demo=0
              AND (m.archive_note IS NULL OR m.archive_note NOT LIKE 'forward-sample%%')
            """
        )
        matches = cur.fetchall()
        cur.execute(
            """
            SELECT time_inplay, home_name, away_name, home_goals, away_goals,
                   attacks_home, attacks_away, dang_attacks_home, dang_attacks_away,
                   shot_on_home, shot_on_away, shot_off_home, shot_off_away,
                   corners_home, corners_away,
                   yellow_cards_home, yellow_cards_away,
                   red_cards_home, red_cards_away,
                   date
            FROM tb_data
            ORDER BY id ASC
            """
        )
        legacy = cur.fetchall()

    if since_days:
        cutoff = (datetime.now() - timedelta(days=max(1, int(since_days)))).date()
        matches = [
            m
            for m in matches
            if (_match_calendar_day(m) or cutoff) >= cutoff
        ]
    if max_matches:
        matches = matches[: max(1, int(max_matches))]

    rebuilt = 0
    skipped = 0
    for match in matches:
        rows = [
            r
            for r in legacy
            if _names_match(r["home_name"], match["home_name"])
            and _names_match(r["away_name"], match["away_name"])
        ]
        match_day = _match_calendar_day(match)
        if match_day:
            dated = []
            for r in rows:
                row_day = _parse_loose_date(r.get("date"))
                if row_day and abs((row_day.date() - match_day).days) <= 1:
                    dated.append(r)
            if dated:
                rows = dated
        if not rows:
            skipped += 1
            continue

        by_minute: dict[int, dict] = {}
        for r in rows:
            try:
                minute = int(float(str(r["time_inplay"] or 0)))
            except ValueError:
                continue
            cor = int(r["corners_home"] or 0) + int(r["corners_away"] or 0)
            soff = int(r["shot_off_home"] or 0) + int(r["shot_off_away"] or 0)
            da = int(r["dang_attacks_home"] or 0) + int(r["dang_attacks_away"] or 0)
            if da <= 0 and cor <= 0 and soff <= 0:
                continue
            by_minute[minute] = r

        if len(by_minute) < 12:
            skipped += 1
            continue

        series = []
        for minute in sorted(by_minute):
            r = by_minute[minute]
            series.append(
                {
                    "minute": minute,
                    "home_goals": int(r["home_goals"] or 0),
                    "away_goals": int(r["away_goals"] or 0),
                    "stats": {
                        "home": {
                            "attacks": int(r["attacks_home"] or 0),
                            "dangerous_attacks": int(r["dang_attacks_home"] or 0),
                            "shot_on": int(r["shot_on_home"] or 0),
                            "shot_off": int(r["shot_off_home"] or 0),
                            "corners": int(r["corners_home"] or 0),
                            "possession": 50,
                            "yellow": int(r["yellow_cards_home"] or 0),
                            "red": int(r["red_cards_home"] or 0),
                        },
                        "away": {
                            "attacks": int(r["attacks_away"] or 0),
                            "dangerous_attacks": int(r["dang_attacks_away"] or 0),
                            "shot_on": int(r["shot_on_away"] or 0),
                            "shot_off": int(r["shot_off_away"] or 0),
                            "corners": int(r["corners_away"] or 0),
                            "possession": 50,
                            "yellow": int(r["yellow_cards_away"] or 0),
                            "red": int(r["red_cards_away"] or 0),
                        },
                    },
                }
            )

        # For finished matches, series must end on the true FT score
        if match.get("status") in {"FT", "AET", "PEN"}:
            last = series[-1]
            if int(last["home_goals"]) != int(match["home_goals"] or 0) or int(
                last["away_goals"]
            ) != int(match["away_goals"] or 0):
                skipped += 1
                continue

        # Keep richer existing series if already denser, real, and score-aligned
        with db_cursor() as cur:
            cur.execute(
                "SELECT * FROM match_snapshots WHERE match_id=%s ORDER BY minute",
                (match["id"],),
            )
            existing = cur.fetchall()
        if existing and _is_real_snapshots(existing) and len(existing) >= len(series):
            last_ex = existing[-1]
            if match.get("status") not in {"FT", "AET", "PEN"} or (
                int(last_ex["home_goals"]) == int(match["home_goals"] or 0)
                and int(last_ex["away_goals"]) == int(match["away_goals"] or 0)
            ):
                skipped += 1
                continue

        with db_cursor(commit=True) as cur:
            _replace_snapshot_series(cur, match["id"], series)
            cur.execute(
                """
                UPDATE matches
                SET archive_note = CASE
                      WHEN status IN ('FT','AET','PEN') THEN 'real-api-stats'
                      ELSE archive_note
                    END
                WHERE id=%s
                """,
                (match["id"],),
            )
        rebuilt += 1

    return {"rebuilt": rebuilt, "skipped": skipped, "matches_scanned": len(matches)}


MINUTE_BIN_LABELS = ["15-30", "31-45", "46-60", "61-75", "76-90"]
ROLLING_WINDOW = 20


def _minute_bin(minute: int) -> int:
    if minute <= 30:
        return 0
    if minute <= 45:
        return 1
    if minute <= 60:
        return 2
    if minute <= 75:
        return 3
    return 4


def _score_state(side: str, score_at: str | None) -> str:
    try:
        home, away = [int(x) for x in str(score_at or "0-0").split("-", 1)]
    except (TypeError, ValueError):
        return "drawing"
    if home == away:
        return "drawing"
    home_ahead = home > away
    if (side or "").lower() == "home":
        return "leading" if home_ahead else "trailing"
    return "leading" if not home_ahead else "trailing"


def _wdl_rates(wins: int, draws: int, losses: int) -> dict:
    decided = wins + losses
    total = wins + draws + losses
    return {
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "signals": total,
        "win_rate": round((wins / decided) * 100, 1) if decided else None,
        "no_lose_rate": round(((wins + draws) / total) * 100, 1) if total else None,
    }


def _group_wdl(signals: list[dict], key_fn) -> dict:
    buckets: OrderedDict[str, dict] = OrderedDict()
    for sig in signals:
        key = str(key_fn(sig) or "—")
        b = buckets.setdefault(key, {"wins": 0, "draws": 0, "losses": 0})
        if sig["result"] == "win":
            b["wins"] += 1
        elif sig["result"] == "lose":
            b["losses"] += 1
        else:
            b["draws"] += 1
    labels = list(buckets.keys())
    wins = [buckets[k]["wins"] for k in labels]
    draws = [buckets[k]["draws"] for k in labels]
    losses = [buckets[k]["losses"] for k in labels]
    rates = [_wdl_rates(w, d, l) for w, d, l in zip(wins, draws, losses)]
    return {
        "labels": labels,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "signals": [r["signals"] for r in rates],
        "win_rate": [r["win_rate"] for r in rates],
        "no_lose_rate": [r["no_lose_rate"] for r in rates],
    }


def _current_streak(signals: list[dict]) -> dict:
    if not signals:
        return {"result": None, "length": 0}
    last = signals[-1]["result"]
    n = 0
    for sig in reversed(signals):
        if sig["result"] != last:
            break
        n += 1
    return {"result": last, "length": n}


def _rolling_decided_win_rate(
    signals: list[dict], window: int = ROLLING_WINDOW
) -> list[float | None]:
    """Win rate over the last `window` decided (W/L) results.

    Draws are skipped so a handful of losses inside a draw-heavy slice
    cannot collapse the line from 100% to 0%.
    """
    rolling: list[float | None] = []
    decided: list[str] = []
    last_valid: float | None = None
    for sig in signals:
        result = sig.get("result")
        if result in ("win", "lose"):
            decided.append(result)
        sample = decided[-window:]
        if len(sample) < window:
            rolling.append(last_valid)
            continue
        wins = sum(1 for r in sample if r == "win")
        last_valid = round((wins / len(sample)) * 100, 1)
        rolling.append(last_valid)
    return rolling


def _build_insights(signals: list[dict], bins: dict, cum_win_rate: list) -> dict:
    rolling = _rolling_decided_win_rate(signals)

    by_side = _group_wdl(signals, lambda s: (s.get("side") or "home").lower())
    by_score = _group_wdl(signals, lambda s: _score_state(s.get("side"), s.get("score_at")))
    # Keep a stable score-state order
    score_order = ["drawing", "trailing", "leading"]
    if by_score["labels"]:
        order_idx = {k: i for i, k in enumerate(by_score["labels"])}
        ordered = [k for k in score_order if k in order_idx] + [
            k for k in by_score["labels"] if k not in score_order
        ]
        by_score = {
            field: [by_score[field][order_idx[k]] for k in ordered]
            if field != "labels"
            else ordered
            for field in by_score
        }

    league_full = _group_wdl(signals, lambda s: (s.get("league") or "").strip() or "—")
    ranked = sorted(
        range(len(league_full["labels"])),
        key=lambda i: (league_full["signals"][i], league_full["win_rate"][i] or -1),
        reverse=True,
    )
    top = ranked[:6]
    by_league = {
        "labels": [league_full["labels"][i] for i in top],
        "wins": [league_full["wins"][i] for i in top],
        "draws": [league_full["draws"][i] for i in top],
        "losses": [league_full["losses"][i] for i in top],
        "signals": [league_full["signals"][i] for i in top],
        "win_rate": [league_full["win_rate"][i] for i in top],
        "no_lose_rate": [league_full["no_lose_rate"][i] for i in top],
    }

    best_bin = None
    for i, label in enumerate(bins["labels"]):
        w, d, l = bins["wins"][i], bins["draws"][i], bins["losses"][i]
        rates = _wdl_rates(w, d, l)
        if rates["signals"] < 3 or rates["win_rate"] is None:
            continue
        if best_bin is None or (rates["win_rate"], rates["signals"]) > (
            best_bin["win_rate"],
            best_bin["signals"],
        ):
            best_bin = {"label": label, **rates}

    decided_rates = [x for x in cum_win_rate if x is not None]
    peak = max(decided_rates) if decided_rates else None
    trough = min(decided_rates) if decided_rates else None
    last20 = next((v for v in reversed(rolling) if v is not None), None)

    win_mins = [int(s["minute"]) for s in signals if s["result"] == "win"]
    lose_mins = [int(s["minute"]) for s in signals if s["result"] == "lose"]

    return {
        "rolling_win_rate": rolling,
        "rolling_n": ROLLING_WINDOW,
        "by_side": by_side,
        "by_score": by_score,
        "by_league": by_league,
        "streak": _current_streak(signals),
        "best_bin": best_bin,
        "peak_wr": peak,
        "trough_wr": trough,
        "last20_wr": last20,
        "avg_minute_win": round(sum(win_mins) / len(win_mins), 1) if win_mins else None,
        "avg_minute_lose": round(sum(lose_mins) / len(lose_mins), 1) if lose_mins else None,
    }


def _build_condition_chart(signals: list[dict]) -> dict:
    """Chart payload: cumulative curve, minute bins, periods, and analysis slices."""
    labels = []
    cum_win_rate = []
    cum_no_lose = []
    results = []
    bins = {
        "labels": MINUTE_BIN_LABELS,
        "wins": [0] * len(MINUTE_BIN_LABELS),
        "draws": [0] * len(MINUTE_BIN_LABELS),
        "losses": [0] * len(MINUTE_BIN_LABELS),
    }
    wins = draws = losses = 0
    for i, sig in enumerate(signals, start=1):
        if sig["result"] == "win":
            wins += 1
        elif sig["result"] == "lose":
            losses += 1
        else:
            draws += 1
        decided = wins + losses
        total = wins + draws + losses
        labels.append(f"#{i}")
        cum_win_rate.append(round((wins / decided) * 100, 1) if decided else None)
        cum_no_lose.append(round(((wins + draws) / total) * 100, 1) if total else None)
        results.append(sig["result"])
        b = _minute_bin(int(sig["minute"]))
        key = {"win": "wins", "draw": "draws", "lose": "losses"}[sig["result"]]
        bins[key][b] += 1
    payload = {
        "labels": labels,
        "cum_win_rate": cum_win_rate,
        "cum_no_lose": cum_no_lose,
        "results": results,
        "minutes": [s["minute"] for s in signals],
        "dates": [s.get("match_date") for s in signals],
        "minute_bins": bins,
        "insights": {},
        "periods": {
            "day": _build_period_bins(signals, "day"),
            "month": _build_period_bins(signals, "month"),
            "year": _build_period_bins(signals, "year"),
        },
    }
    if signals:
        try:
            payload["insights"] = _build_insights(signals, bins, cum_win_rate)
        except Exception:
            payload["insights"] = {}
    return payload


def forward_test_condition(
    condition_id: int | None = None,
    limit_matches: int | None = None,
    include_disabled: bool = False,
) -> dict:
    """Run forward test for one condition or all conditions on REAL stats only.

    By default uses every finished match that has real chart stats, and only
    enabled conditions (disabled / ZZ duplicates stay out of Lab KPIs).
    Pass a positive limit_matches only when intentionally sampling.
    """
    if condition_id:
        cond = get_condition(condition_id)
        conditions = [cond] if cond else []
    else:
        conditions = list_conditions(with_hits=False)
        if not include_disabled:
            conditions = [
                c
                for c in conditions
                if c.get("is_enabled")
                and not str(c.get("name") or "").startswith("ZZ")
            ]

    if not conditions:
        return {"ok": False, "error": "No conditions", "results": [], "data_mode": "real"}

    lim: int | None = 80
    if limit_matches is not None and str(limit_matches).strip() != "":
        try:
            n = int(limit_matches)
            lim = n if n > 0 else None
        except (TypeError, ValueError):
            lim = 80

    # Oldest-first so cumulative curves read chronologically
    matches = list(reversed(_list_real_test_matches(lim)))

    parsed = []
    for cond in conditions:
        rules = _parse_rules(cond["rules"])
        parsed.append(
            {
                "cond": cond,
                "rules": rules,
                "window": int(rules.get("window") or 8),
                "min_m": int(rules.get("min_minute") or 15),
                "max_m": int(rules.get("max_minute") or 85),
                "cooldown": max(1, int(cond.get("cooldown_minutes") or 10)),
                "signal_once": (rules.get("signal_mode") or "multi") == "once",
                "signals": [],
                "matches_hit": 0,
            }
        )

    # One round-trip for all snapshots (important when testing every match)
    snaps_by_match: dict[int, list[dict]] = {}
    match_ids = [m["id"] for m in matches]
    if match_ids:
        placeholders = ",".join(["%s"] * len(match_ids))
        with db_cursor() as cur:
            cur.execute(
                f"""
                SELECT match_id, minute, home_goals, away_goals,
                       attacks_home, attacks_away,
                       dang_attacks_home, dang_attacks_away,
                       shot_on_home, shot_on_away,
                       shot_off_home, shot_off_away,
                       corners_home, corners_away,
                       possession_home, possession_away
                FROM match_snapshots
                WHERE match_id IN ({placeholders})
                ORDER BY match_id ASC, minute ASC, id ASC
                """,
                match_ids,
            )
            for row in cur.fetchall():
                snaps_by_match.setdefault(row["match_id"], []).append(row)

    tested = 0
    for match in matches:
        snapshots = snaps_by_match.get(match["id"]) or []
        if not _is_real_snapshots(snapshots):
            continue
        tested += 1

        # One shape read per minute, shared across every condition window.
        analysis_cache: dict[tuple[int, int], dict] = {}
        base_cache: dict[int, dict] = {}
        state = [
            {"p": p, "done": False, "last_hit": -999, "hit_in_match": False}
            for p in parsed
        ]

        for snap in snapshots:
            minute = int(snap["minute"])
            if all(s["done"] for s in state):
                break
            for s in state:
                if s["done"]:
                    continue
                p = s["p"]
                if minute < p["min_m"] or minute > p["max_m"]:
                    continue
                if (not p["signal_once"]) and minute - s["last_hit"] < p["cooldown"]:
                    continue

                key = (minute, p["window"])
                if key not in analysis_cache:
                    analysis_cache[key] = _build_analysis_at(
                        snapshots, minute, p["window"], base_cache
                    )
                hit = _match_condition(
                    p["rules"],
                    analysis_cache[key],
                    int(snap["home_goals"]),
                    int(snap["away_goals"]),
                )
                if not hit:
                    continue

                side = hit["side"]
                fin_h = int(match["home_goals"] or 0)
                fin_a = int(match["away_goals"] or 0)
                at_h = int(snap["home_goals"] or 0)
                at_a = int(snap["away_goals"] or 0)
                result = _outcome(side, fin_h, fin_a)
                delta = _goal_delta(side, at_h, at_a, fin_h, fin_a)
                p["signals"].append(
                    {
                        "match_id": match["id"],
                        "league": match.get("league_name"),
                        "home_name": match["home_name"],
                        "away_name": match["away_name"],
                        "minute": minute,
                        "side": side,
                        "score_at": f"{at_h}-{at_a}",
                        "final": f"{fin_h}-{fin_a}",
                        "result": result,
                        "goal_delta": delta,
                        "dang_lead": hit.get("dang_lead"),
                        "shot_gain": hit.get("shot_gain"),
                        "match_date": _match_date_key(match),
                    }
                )
                if not s["hit_in_match"]:
                    p["matches_hit"] += 1
                    s["hit_in_match"] = True
                s["last_hit"] = minute
                # once = first signal only; multi = keep scanning with cooldown
                if p["signal_once"]:
                    s["done"] = True

    results = []
    for p in parsed:
        signals = p["signals"]
        wins = sum(1 for s in signals if s["result"] == "win")
        draws = sum(1 for s in signals if s["result"] == "draw")
        losses = sum(1 for s in signals if s["result"] == "lose")
        scored_after = sum(1 for s in signals if s["goal_delta"] > 0)
        decided = wins + losses
        win_rate = round((wins / decided) * 100, 1) if decided else None
        no_lose_rate = (
            round(((wins + draws) / len(signals)) * 100, 1) if signals else None
        )
        results.append(
            {
                "condition_id": p["cond"]["id"],
                "name": pack_label(
                    resolve_code(p["cond"].get("name"), p["rules"]),
                    p["cond"]["name"],
                ),
                "rules": p["rules"],
                "sample_matches": tested,
                "matches_hit": p["matches_hit"],
                "signals": len(signals),
                "wins": wins,
                "draws": draws,
                "losses": losses,
                "win_rate": win_rate,
                "no_lose_rate": no_lose_rate,
                "score_after_rate": (
                    round((scored_after / len(signals)) * 100, 1) if signals else None
                ),
                "chart": _build_condition_chart(signals),
                "recent": list(reversed(signals[-60:])),
            }
        )

    results.sort(
        key=lambda r: (
            r["win_rate"] is not None,
            r["win_rate"] or -1,
            r["signals"],
        ),
        reverse=True,
    )
    return {
        "ok": True,
        "data_mode": "real",
        "tested_matches": tested,
        "results": results,
        "include_disabled": bool(include_disabled),
        "note": translate("lab.note_test"),
        "generated_at": app_now().strftime("%Y-%m-%d %H:%M:%S ICT"),
    }


def prepare_forward_samples(days: int = 2, max_fixtures: int = 25) -> dict:
    """Purge bad/synthetic samples, rebuild real snapshots from tb_data, sync live."""
    from app.services.sync import sync_live_matches

    purged = purge_synthetic_samples()
    quarantined = purge_score_mismatched_snapshots()
    rebuilt = rebuild_snapshots_from_tb_data()
    # Second pass: drop any rebuild that still ends on the wrong FT score
    quarantined_after = purge_score_mismatched_snapshots()
    sync_info = {}
    try:
        sync_info = sync_live_matches(force=True) or {}
    except Exception as exc:
        sync_info = {"ok": False, "error": str(exc)}

    real_ready = len(_list_real_test_matches())
    live_real = 0
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS n
            FROM matches m
            WHERE m.is_demo=0
              AND m.status IN ('LIVE','1H','2H','HT','ET','BT','P','INT')
              AND (SELECT MAX(corners_home + corners_away)
                     FROM match_snapshots s WHERE s.match_id=m.id) > 0
              AND (SELECT COUNT(*) FROM match_snapshots s WHERE s.match_id=m.id) >= 12
            """
        )
        live_real = int((cur.fetchone() or {}).get("n") or 0)

    return {
        "ok": True,
        "data_mode": "real",
        "purged_synthetic": purged,
        "quarantined_score_mismatch": (
            quarantined.get("matches", 0) + quarantined_after.get("matches", 0)
        ),
        "rebuilt_from_tb_data": rebuilt.get("rebuilt", 0),
        "rebuild_skipped": rebuilt.get("skipped", 0),
        "real_ft_ready": real_ready,
        "live_real_tracking": live_real,
        "sync": {
            "matches": sync_info.get("matches"),
            "sources": sync_info.get("sources"),
            "error": sync_info.get("error"),
        },
        "imported": rebuilt.get("rebuilt", 0),
        "skipped": rebuilt.get("skipped", 0),
        "errors": 1 if sync_info.get("error") else 0,
        "days": days,
        "max_fixtures": max_fixtures,
        "note": translate("lab.note_prepare"),
    }
