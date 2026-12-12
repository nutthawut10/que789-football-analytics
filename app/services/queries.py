from __future__ import annotations

import time

from app.db import db_cursor
from app.services.analyzer import analyze_match
from app.services.conditions import scan_condition_triggers
from app.services.signals import chart_quality, half_periods, signal_timeline
from app.timeutil import format_dt

LIVE_STATUSES = ("LIVE", "1H", "2H", "HT", "ET", "BT", "P", "INT")
HISTORY_STATUSES = ("FT", "AET", "PEN")
# Finished-match totals change slowly. Reuse them across history pages.
_HISTORY_COUNT_TTL = 20.0
_HISTORY_COUNTS: dict[tuple[str, str], tuple[float, int, int, int]] = {}


def _coalesce_elapsed(status: str | None, elapsed, snap_minute=None) -> int:
    """Normalize live clock for UI when provider leaves elapsed empty."""
    st = (status or "").upper()
    el = int(elapsed or 0)
    snap = int(snap_minute or 0) if snap_minute is not None else 0
    best = max(el, snap)
    if best > 0:
        return best
    if st == "HT":
        return 45
    if st == "2H":
        return 46
    if st in {"ET", "BT"}:
        return 90
    if st in {"1H", "LIVE", "INT"}:
        return 1
    return 0


def _delta(latest, previous) -> int | None:
    if previous is None or latest is None:
        return None
    try:
        return int(latest) - int(previous)
    except (TypeError, ValueError):
        return None


def _span_gains(r: dict, dang_h: int, dang_a: int, tag: str) -> dict:
    """Gains from the latest snapshot back to the row aliased as ``tag``."""
    shot_on_h = int(r.get("shot_on_home") or 0)
    shot_on_a = int(r.get("shot_on_away") or 0)
    shot_off_h = int(r.get("shot_off_home") or 0)
    shot_off_a = int(r.get("shot_off_away") or 0)
    prev_on_h = r.get(f"{tag}_shot_on_home")
    prev_on_a = r.get(f"{tag}_shot_on_away")
    prev_off_h = r.get(f"{tag}_shot_off_home")
    prev_off_a = r.get(f"{tag}_shot_off_away")
    return {
        "dang_h": _delta(dang_h, r.get(f"{tag}_dang_home")),
        "dang_a": _delta(dang_a, r.get(f"{tag}_dang_away")),
        "on_h": _delta(shot_on_h, prev_on_h),
        "on_a": _delta(shot_on_a, prev_on_a),
        "shot_h": _delta(
            shot_on_h + shot_off_h,
            None if prev_on_h is None else int(prev_on_h or 0) + int(prev_off_h or 0),
        ),
        "shot_a": _delta(
            shot_on_a + shot_off_a,
            None if prev_on_a is None else int(prev_on_a or 0) + int(prev_off_a or 0),
        ),
        "cor_h": _delta(r.get("corners_home") or 0, r.get(f"{tag}_corners_home")),
        "cor_a": _delta(r.get("corners_away") or 0, r.get(f"{tag}_corners_away")),
    }


def _window_stats(r: dict, dang_h: int, dang_a: int) -> dict:
    """Gains for the 5, 8 and 10 minute windows the chart uses."""
    w8 = _span_gains(r, dang_h, dang_a, "prev")
    w5 = _span_gains(r, dang_h, dang_a, "p5")
    w10 = _span_gains(r, dang_h, dang_a, "p10")
    shot_on_h = int(r.get("shot_on_home") or 0)
    shot_on_a = int(r.get("shot_on_away") or 0)
    shot_off_h = int(r.get("shot_off_home") or 0)
    shot_off_a = int(r.get("shot_off_away") or 0)
    return {
        "dang_gain_home": w8["dang_h"],
        "dang_gain_away": w8["dang_a"],
        "shot_on_gain_home": w8["on_h"],
        "shot_on_gain_away": w8["on_a"],
        "shot_gain_home": w8["shot_h"],
        "shot_gain_away": w8["shot_a"],
        "corner_gain_home": w8["cor_h"],
        "corner_gain_away": w8["cor_a"],
        "dang_gain_home_5": w5["dang_h"],
        "dang_gain_away_5": w5["dang_a"],
        "shot_on_gain_home_5": w5["on_h"],
        "shot_on_gain_away_5": w5["on_a"],
        "shot_gain_home_5": w5["shot_h"],
        "shot_gain_away_5": w5["shot_a"],
        "corner_gain_home_5": w5["cor_h"],
        "corner_gain_away_5": w5["cor_a"],
        "dang_gain_home_10": w10["dang_h"],
        "dang_gain_away_10": w10["dang_a"],
        "shot_on_gain_home_10": w10["on_h"],
        "shot_on_gain_away_10": w10["on_a"],
        "shot_gain_home_10": w10["shot_h"],
        "shot_gain_away_10": w10["shot_a"],
        "corner_gain_home_10": w10["cor_h"],
        "corner_gain_away_10": w10["cor_a"],
        "shots_known": (shot_on_h + shot_on_a + shot_off_h + shot_off_a) > 0,
    }


def _serialize_match_row(r: dict) -> dict:
    dang_h = r.get("dang_attacks_home") or 0
    dang_a = r.get("dang_attacks_away") or 0
    fid = r.get("api_fixture_id")
    watched = bool(r.get("watch_id"))
    status = r["status"]
    elapsed = _coalesce_elapsed(status, r.get("elapsed"), r.get("snap_minute"))
    return {
        "id": r["id"],
        "api_fixture_id": fid,
        "status": status,
        "elapsed": elapsed,
        "home_goals": r["home_goals"],
        "away_goals": r["away_goals"],
        "is_demo": bool(r["is_demo"]),
        "league": r["league_name"],
        "country": r["league_country"],
        "league_logo": r["league_logo"],
        "league_id": r.get("league_id"),
        "home_name": r["home_name"],
        "away_name": r["away_name"],
        "home_logo": r["home_logo"],
        "away_logo": r["away_logo"],
        "kickoff_at": format_dt(r.get("kickoff_at"), with_tz=True),
        "finished_at": format_dt(r.get("finished_at"), with_tz=True),
        "snapshot_count": int(r.get("snapshot_count") or 0),
        "event_count": int(r.get("event_count") or 0),
        "chart_source": r.get("chart_source"),
        "watched": watched,
        "stats": {
            "attacks_home": r.get("attacks_home") or 0,
            "attacks_away": r.get("attacks_away") or 0,
            "dang_attacks_home": dang_h,
            "dang_attacks_away": dang_a,
            "diff": dang_h - dang_a,
            "shot_on_home": r.get("shot_on_home") or 0,
            "shot_on_away": r.get("shot_on_away") or 0,
            "shot_off_home": r.get("shot_off_home") or 0,
            "shot_off_away": r.get("shot_off_away") or 0,
            "corners_home": r.get("corners_home") or 0,
            "corners_away": r.get("corners_away") or 0,
            "possession_home": int(r.get("possession_home") or 0),
            "possession_away": int(r.get("possession_away") or 0),
            **_window_stats(r, dang_h, dang_a),
        },
        "last_synced_at": format_dt(r.get("last_synced_at"), with_tz=True),
    }


_MATCH_SELECT_TMPL = """
SELECT
  m.id, m.api_fixture_id, m.status, m.elapsed, m.home_goals, m.away_goals, m.is_demo,
  m.last_synced_at, m.kickoff_at, m.finished_at, m.league_id, m.chart_source,
  lh.name AS league_name, lh.country AS league_country, lh.logo_url AS league_logo,
  th.name AS home_name, th.logo_url AS home_logo,
  ta.name AS away_name, ta.logo_url AS away_logo,
  s.dang_attacks_home, s.dang_attacks_away,
  s.shot_on_home, s.shot_on_away,
  s.shot_off_home, s.shot_off_away,
  s.corners_home, s.corners_away,
  s.possession_home, s.possession_away,
  s.attacks_home, s.attacks_away,
  s.minute AS snap_minute,
  p.dang_attacks_home AS prev_dang_home,
  p.dang_attacks_away AS prev_dang_away,
  p.shot_on_home AS prev_shot_on_home,
  p.shot_on_away AS prev_shot_on_away,
  p.shot_off_home AS prev_shot_off_home,
  p.shot_off_away AS prev_shot_off_away,
  p.corners_home AS prev_corners_home,
  p.corners_away AS prev_corners_away,
  {extra_cols}{counts}
  w.id AS watch_id
FROM matches m
JOIN teams th ON th.id = m.home_team_id
JOIN teams ta ON ta.id = m.away_team_id
LEFT JOIN leagues lh ON lh.id = m.league_id
LEFT JOIN watchlist w ON w.api_fixture_id = m.api_fixture_id
LEFT JOIN match_snapshots s ON s.id = (
  SELECT s2.id FROM match_snapshots s2
  WHERE s2.match_id = m.id
  ORDER BY s2.minute DESC, s2.id DESC
  LIMIT 1
)
LEFT JOIN match_snapshots p ON p.id = (
  SELECT p2.id FROM match_snapshots p2
  WHERE p2.match_id = m.id
    AND p2.minute <= GREATEST(0, COALESCE(s.minute, 0) - 8)
  ORDER BY p2.minute DESC, p2.id DESC
  LIMIT 1
)
{extra_joins}
"""

def _snap_join(alias: str, minutes_back: int) -> str:
    return f"""
LEFT JOIN match_snapshots {alias} ON {alias}.id = (
  SELECT {alias}s.id FROM match_snapshots {alias}s
  WHERE {alias}s.match_id = m.id
    AND {alias}s.minute <= GREATEST(0, COALESCE(s.minute, 0) - {minutes_back})
  ORDER BY {alias}s.minute DESC, {alias}s.id DESC
  LIMIT 1
)
"""


def _snap_cols(alias: str) -> str:
    return f"""{alias}.dang_attacks_home AS {alias}_dang_home,
  {alias}.dang_attacks_away AS {alias}_dang_away,
  {alias}.shot_on_home AS {alias}_shot_on_home,
  {alias}.shot_on_away AS {alias}_shot_on_away,
  {alias}.shot_off_home AS {alias}_shot_off_home,
  {alias}.shot_off_away AS {alias}_shot_off_away,
  {alias}.corners_home AS {alias}_corners_home,
  {alias}.corners_away AS {alias}_corners_away,
  """


_MATCH_SELECT = _MATCH_SELECT_TMPL.format(
    extra_cols="",
    extra_joins="",
    counts="""(SELECT COUNT(*) FROM match_snapshots sx WHERE sx.match_id=m.id) AS snapshot_count,
  (SELECT COUNT(*) FROM match_events ex WHERE ex.match_id=m.id) AS event_count,"""
)
# Live rows only need to know whether any snapshot exists, for the clock label.
# 5′ and 10′ joins let the board pick the same clearest window as the match page.
_LIVE_MATCH_SELECT = _MATCH_SELECT_TMPL.format(
    extra_cols=_snap_cols("p5") + _snap_cols("p10"),
    extra_joins=_snap_join("p5", 5) + _snap_join("p10", 10),
    counts="""CASE WHEN s.id IS NULL THEN 0 ELSE 1 END AS snapshot_count,
  0 AS event_count,"""
)


def list_live_matches() -> list[dict]:
    placeholders = ",".join(["%s"] * len(LIVE_STATUSES))
    with db_cursor() as cur:
        cur.execute(
            f"""
            {_LIVE_MATCH_SELECT}
            WHERE m.status IN ({placeholders})
            ORDER BY (w.id IS NULL) ASC, m.is_demo ASC, m.elapsed DESC, m.id DESC
            """,
            LIVE_STATUSES,
        )
        rows = cur.fetchall()
    return [_serialize_match_row(r) for r in rows]


def list_history_matches(
    limit: int = 24,
    offset: int = 0,
    q: str = "",
    chart: str = "all",
) -> dict:
    """Paginated finished matches. chart: all | yes | no"""
    limit = max(1, min(int(limit or 24), 100))
    offset = max(0, int(offset or 0))
    placeholders = ",".join(["%s"] * len(HISTORY_STATUSES))
    params: list = list(HISTORY_STATUSES)
    where = f"m.is_demo=0 AND (m.status IN ({placeholders}) OR m.finished_at IS NOT NULL)"
    if q:
        where += " AND (th.name LIKE %s OR ta.name LIKE %s OR lh.name LIKE %s OR lh.country LIKE %s)"
        like = f"%{q.strip()}%"
        params.extend([like, like, like, like])

    chart_mode = (chart or "all").lower()
    # One grouped pass is faster than counting snapshots once per finished match.
    has_chart = """
      m.id IN (
        SELECT match_id FROM match_snapshots
        GROUP BY match_id
        HAVING COUNT(*) >= 2
      )
    """
    if chart_mode == "yes":
        where += f" AND {has_chart}"
    elif chart_mode == "no":
        where += f" AND NOT ({has_chart})"

    base_from = """
      FROM matches m
      JOIN teams th ON th.id = m.home_team_id
      JOIN teams ta ON ta.id = m.away_team_id
      LEFT JOIN leagues lh ON lh.id = m.league_id
    """

    cache_key = ((q or "").strip(), chart_mode)
    cached_counts = _HISTORY_COUNTS.get(cache_key)
    fresh_counts = (
        cached_counts is not None
        and (time.time() - cached_counts[0]) < _HISTORY_COUNT_TTL
    )
    if fresh_counts:
        total, total_all, with_charts = cached_counts[1], cached_counts[2], cached_counts[3]

    with db_cursor() as cur:
        if not fresh_counts:
            cur.execute(
                f"SELECT COUNT(*) AS c {base_from} WHERE {where}",
                params,
            )
            total = int(cur.fetchone()["c"])

            # Global KPIs (ignore chart filter, keep search)
            kpi_params: list = list(HISTORY_STATUSES)
            kpi_where = (
                f"m.is_demo=0 AND (m.status IN ({placeholders}) OR m.finished_at IS NOT NULL)"
            )
            if q:
                kpi_where += (
                    " AND (th.name LIKE %s OR ta.name LIKE %s OR lh.name LIKE %s OR lh.country LIKE %s)"
                )
                like = f"%{q.strip()}%"
                kpi_params.extend([like, like, like, like])
            cur.execute(
                f"""
                SELECT
                  COUNT(*) AS total_all,
                  SUM(CASE WHEN (
                    SELECT COUNT(*) FROM match_snapshots sx WHERE sx.match_id=m.id
                  ) >= 2 THEN 1 ELSE 0 END) AS with_charts
                {base_from}
                WHERE {kpi_where}
                """,
                kpi_params,
            )
            kpi = cur.fetchone() or {}
            total_all = int(kpi.get("total_all") or 0)
            with_charts = int(kpi.get("with_charts") or 0)
            _HISTORY_COUNTS[cache_key] = (time.time(), total, total_all, with_charts)

        cur.execute(
            f"""
            {_MATCH_SELECT}
            WHERE {where}
            ORDER BY COALESCE(m.finished_at, m.last_synced_at, m.kickoff_at) DESC, m.id DESC
            LIMIT %s OFFSET %s
            """,
            (*params, limit, offset),
        )
        rows = cur.fetchall()

    pages = max(1, (total + limit - 1) // limit) if total else 1
    page = (offset // limit) + 1
    return {
        "total": total,
        "total_all": total_all,
        "with_charts": with_charts,
        "limit": limit,
        "offset": offset,
        "page": page,
        "pages": pages,
        "has_prev": page > 1,
        "has_next": page < pages,
        "chart": chart_mode,
        "q": q or "",
        "matches": [_serialize_match_row(r) for r in rows],
    }


def get_match_detail(match_id: int) -> dict | None:
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT
              m.*, lh.name AS league_name, lh.country AS league_country, lh.logo_url AS league_logo,
              th.name AS home_name, th.logo_url AS home_logo,
              ta.name AS away_name, ta.logo_url AS away_logo,
              w.id AS watch_id
            FROM matches m
            JOIN teams th ON th.id = m.home_team_id
            JOIN teams ta ON ta.id = m.away_team_id
            LEFT JOIN leagues lh ON lh.id = m.league_id
            LEFT JOIN watchlist w ON w.api_fixture_id = m.api_fixture_id
            WHERE m.id=%s
            """,
            (match_id,),
        )
        match = cur.fetchone()
        if not match:
            return None

        cur.execute(
            """
            SELECT * FROM match_snapshots
            WHERE match_id=%s
            ORDER BY minute ASC, id ASC
            """,
            (match_id,),
        )
        snapshots = cur.fetchall()

        cur.execute(
            """
            SELECT minute, team_side, event_type, detail, player_name
            FROM match_events
            WHERE match_id=%s
            ORDER BY minute ASC, id ASC
            """,
            (match_id,),
        )
        events = cur.fetchall()

    chart = build_chart_payload(snapshots)
    latest = snapshots[-1] if snapshots else None
    snap_max = latest["minute"] if latest else None
    elapsed = _coalesce_elapsed(match["status"], match["elapsed"], snap_max)
    analysis = analyze_match(snapshots, elapsed)
    periods = half_periods(snapshots, match.get("status"))
    signals = signal_timeline(snapshots)
    triggers = scan_condition_triggers(snapshots, enabled_only=False)
    quality = chart_quality(
        match.get("chart_source"), len(snapshots), len(events)
    )
    watched = bool(match.get("watch_id"))
    try:
        from app.services.match_intel import build_match_intel

        intel = build_match_intel(match, snapshots, events, analysis)
    except Exception:
        import logging

        logging.getLogger(__name__).exception("build_match_intel failed for match %s", match_id)
        intel = {}

    return {
        "id": match["id"],
        "api_fixture_id": match.get("api_fixture_id"),
        "status": match["status"],
        "elapsed": elapsed,
        "home_goals": match["home_goals"],
        "away_goals": match["away_goals"],
        "is_demo": bool(match["is_demo"]),
        "league": match["league_name"],
        "country": match["league_country"],
        "league_logo": match["league_logo"],
        "home_name": match["home_name"],
        "away_name": match["away_name"],
        "home_logo": match["home_logo"],
        "away_logo": match["away_logo"],
        "kickoff_at": format_dt(match.get("kickoff_at"), with_tz=True),
        "finished_at": format_dt(match.get("finished_at"), with_tz=True),
        "is_history": match["status"] in HISTORY_STATUSES or bool(match.get("finished_at")),
        "latest": latest,
        "chart": chart,
        "events": events,
        "analysis": analysis,
        "periods": periods,
        "signals": signals,
        "triggers": triggers,
        "quality": quality,
        "watched": watched,
        "intel": intel,
        "snapshot_count": len(snapshots),
        "event_count": len(events),
        "share": {
            "path": f"/match/{match['id']}",
            "title": f"{match['home_name']} {match['home_goals']}-{match['away_goals']} {match['away_name']}",
            "text": (
                f"{match.get('league_name') or 'Match'} · "
                f"{match['home_name']} {match['home_goals']}-{match['away_goals']} {match['away_name']} · "
                f"{analysis.get('title') or 'Que789'}"
            ),
        },
    }


def build_chart_payload(snapshots: list[dict]) -> dict:
    labels = []
    home_dang = []
    away_dang_neg = []
    diff = []
    shot_on_home = []
    shot_on_away_neg = []
    shot_off_home = []
    shot_off_away_neg = []
    possession_home = []
    corners_home = []
    corners_away = []

    prev_on_h = prev_on_a = prev_off_h = prev_off_a = 0
    for s in snapshots:
        labels.append(s["minute"])
        h = s["dang_attacks_home"]
        a = s["dang_attacks_away"]
        home_dang.append(h)
        away_dang_neg.append(-a)
        diff.append(h - a)

        # Per-minute bars (delta), Soccer789 style
        on_h = s["shot_on_home"] - prev_on_h
        on_a = s["shot_on_away"] - prev_on_a
        off_h = s["shot_off_home"] - prev_off_h
        off_a = s["shot_off_away"] - prev_off_a
        shot_on_home.append(max(0, on_h))
        shot_on_away_neg.append(-max(0, on_a))
        shot_off_home.append(max(0, off_h))
        shot_off_away_neg.append(-max(0, off_a))
        prev_on_h, prev_on_a = s["shot_on_home"], s["shot_on_away"]
        prev_off_h, prev_off_a = s["shot_off_home"], s["shot_off_away"]

        possession_home.append(s["possession_home"])
        corners_home.append(s["corners_home"])
        corners_away.append(s["corners_away"])

    return {
        "labels": labels,
        "dangerous": {
            "home": home_dang,
            "away": away_dang_neg,
            "diff": diff,
        },
        "shots": {
            "on_home": shot_on_home,
            "on_away": shot_on_away_neg,
            "off_home": shot_off_home,
            "off_away": shot_off_away_neg,
        },
        "possession_home": possession_home,
        "corners_home": corners_home,
        "corners_away": corners_away,
    }


def search_matches(q: str, limit: int = 30) -> dict:
    """Global search across live + history matches by team/league."""
    q = (q or "").strip()
    limit = max(5, min(int(limit or 30), 60))
    if len(q) < 2:
        return {"q": q, "count": 0, "matches": []}
    like = f"%{q}%"
    with db_cursor() as cur:
        cur.execute(
            f"""
            {_MATCH_SELECT}
            WHERE (th.name LIKE %s OR ta.name LIKE %s OR lh.name LIKE %s OR lh.country LIKE %s)
            ORDER BY
              CASE WHEN m.status IN ('LIVE','1H','2H','HT','ET','BT','P','INT') THEN 0 ELSE 1 END,
              m.kickoff_at DESC, m.id DESC
            LIMIT %s
            """,
            (like, like, like, like, limit),
        )
        rows = cur.fetchall()
    return {
        "q": q,
        "count": len(rows),
        "matches": [_serialize_match_row(r) for r in rows],
    }
