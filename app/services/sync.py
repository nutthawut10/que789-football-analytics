"""Sync live fixtures into MySQL snapshots."""

from __future__ import annotations

import threading
import time

from app.config import Config
from app.db import db_cursor, set_scrape_cache
from app.timeutil import format_dt, now as app_now, parse_api_datetime
from app.services.api_football import (
    ApiFootballBudgetError,
    ApiFootballClient,
    ApiFootballError,
    empty_stats,
    extract_team_stats,
    parse_events,
    stats_have_signal,
    synthesize_snapshots_from_events,
)
from app.services.demo_data import seed_demo_matches
from app.services import api_budget, fotmob, totalcorner

_last_sync_at = 0.0
_last_sync_result: dict = {"mode": "idle", "matches": 0}
_last_stats_fetch_at = 0.0
_stats_rr_offset = 0
_sync_lock = threading.Lock()


def get_last_sync() -> dict:
    return {
        **_last_sync_result,
        "last_sync_at": _last_sync_at,
        "age_seconds": int(time.time() - _last_sync_at) if _last_sync_at else None,
        "budget": api_budget.snapshot(),
    }


def log_sync(source: str, status: str, message: str):
    with db_cursor(commit=True) as cur:
        cur.execute(
            "INSERT INTO sync_logs (source, status, message) VALUES (%s,%s,%s)",
            (source, status, message[:480]),
        )


def _upsert_league(cur, api_id, name, country, logo):
    if api_id is not None:
        cur.execute("SELECT id FROM leagues WHERE api_id=%s", (api_id,))
        row = cur.fetchone()
        if row:
            cur.execute(
                "UPDATE leagues SET name=%s, country=%s, logo_url=%s WHERE id=%s",
                (name, country, logo, row["id"]),
            )
            return row["id"]
    cur.execute("SELECT id FROM leagues WHERE name=%s", (name,))
    row = cur.fetchone()
    if row:
        return row["id"]
    cur.execute(
        "INSERT INTO leagues (api_id, name, country, logo_url) VALUES (%s,%s,%s,%s)",
        (api_id, name, country, logo),
    )
    return cur.lastrowid


def _upsert_team(cur, api_id, name, logo):
    if api_id is not None:
        cur.execute("SELECT id FROM teams WHERE api_id=%s", (api_id,))
        row = cur.fetchone()
        if row:
            cur.execute(
                "UPDATE teams SET name=%s, logo_url=%s WHERE id=%s",
                (name, logo, row["id"]),
            )
            return row["id"]
    cur.execute("SELECT id FROM teams WHERE name=%s", (name,))
    row = cur.fetchone()
    if row:
        cur.execute("UPDATE teams SET logo_url=%s WHERE id=%s", (logo, row["id"]))
        return row["id"]
    cur.execute(
        "INSERT INTO teams (api_id, name, short_name, logo_url) VALUES (%s,%s,%s,%s)",
        (api_id, name, (name or "")[:12], logo),
    )
    return cur.lastrowid


def _insert_snapshot_row(cur, match_id: int, minute: int, goals: tuple[int, int], stats: dict):
    home = stats["home"]
    away = stats["away"]
    cur.execute(
        """
        INSERT INTO match_snapshots
        (match_id, minute, home_goals, away_goals, attacks_home, attacks_away,
         dang_attacks_home, dang_attacks_away, shot_on_home, shot_on_away,
         shot_off_home, shot_off_away, corners_home, corners_away,
         possession_home, possession_away, yellow_home, yellow_away, red_home, red_away)
        VALUES
        (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON DUPLICATE KEY UPDATE
          home_goals=VALUES(home_goals), away_goals=VALUES(away_goals),
          attacks_home=VALUES(attacks_home), attacks_away=VALUES(attacks_away),
          dang_attacks_home=VALUES(dang_attacks_home), dang_attacks_away=VALUES(dang_attacks_away),
          shot_on_home=VALUES(shot_on_home), shot_on_away=VALUES(shot_on_away),
          shot_off_home=VALUES(shot_off_home), shot_off_away=VALUES(shot_off_away),
          corners_home=VALUES(corners_home), corners_away=VALUES(corners_away),
          possession_home=VALUES(possession_home), possession_away=VALUES(possession_away),
          yellow_home=VALUES(yellow_home), yellow_away=VALUES(yellow_away),
          red_home=VALUES(red_home), red_away=VALUES(red_away),
          recorded_at=CURRENT_TIMESTAMP
        """,
        (
            match_id,
            minute,
            goals[0],
            goals[1],
            home["attacks"],
            away["attacks"],
            home["dangerous_attacks"],
            away["dangerous_attacks"],
            home["shot_on"],
            away["shot_on"],
            home["shot_off"],
            away["shot_off"],
            home["corners"],
            away["corners"],
            home["possession"],
            away["possession"],
            home["yellow"],
            away["yellow"],
            home["red"],
            away["red"],
        ),
    )


def _row_to_stats(row: dict) -> dict:
    return {
        "home": {
            "attacks": row["attacks_home"],
            "dangerous_attacks": row["dang_attacks_home"],
            "shot_on": row["shot_on_home"],
            "shot_off": row["shot_off_home"],
            "corners": row["corners_home"],
            "possession": row["possession_home"],
            "yellow": row["yellow_home"],
            "red": row["red_home"],
        },
        "away": {
            "attacks": row["attacks_away"],
            "dangerous_attacks": row["dang_attacks_away"],
            "shot_on": row["shot_on_away"],
            "shot_off": row["shot_off_away"],
            "corners": row["corners_away"],
            "possession": row["possession_away"],
            "yellow": row["yellow_away"],
            "red": row["red_away"],
        },
    }


def _latest_snapshot(cur, match_id: int) -> dict | None:
    cur.execute(
        """
        SELECT * FROM match_snapshots
        WHERE match_id=%s
        ORDER BY minute DESC, id DESC
        LIMIT 1
        """,
        (match_id,),
    )
    return cur.fetchone()


def _series_is_blank(cur, match_id: int) -> bool:
    """True when snapshots exist but have no DA/shots/corners signal."""
    cur.execute(
        """
        SELECT COUNT(*) AS c,
               COALESCE(SUM(
                 dang_attacks_home + dang_attacks_away
                 + shot_on_home + shot_on_away
                 + shot_off_home + shot_off_away
                 + corners_home + corners_away
               ), 0) AS sig
        FROM match_snapshots
        WHERE match_id=%s
        """,
        (match_id,),
    )
    row = cur.fetchone() or {}
    return int(row.get("c") or 0) > 0 and int(row.get("sig") or 0) == 0


def _save_snapshot(cur, match_id: int, minute: int, goals: tuple[int, int], stats: dict):
    """Save snapshot only when stats have signal; never poison charts with empty zeros."""
    minute = max(0, int(minute or 0))
    if not stats_have_signal(stats):
        return False

    prev = _latest_snapshot(cur, match_id)
    if prev and not stats_have_signal(_row_to_stats(prev)):
        # Wipe zero-only history then seed baseline + current
        cur.execute("DELETE FROM match_snapshots WHERE match_id=%s", (match_id,))
        prev = None
    elif _series_is_blank(cur, match_id):
        cur.execute("DELETE FROM match_snapshots WHERE match_id=%s", (match_id,))
        prev = None

    if not prev:
        # Do not seed a zero minute-0 row — gap-fill used to copy it across
        # the whole match and flatten charts for leagues without live stats.
        _insert_snapshot_row(cur, match_id, minute, goals, stats)
        return True

    last_minute = int(prev["minute"])
    if minute > last_minute + 1:
        carry = _row_to_stats(prev)
        # Only interpolate when we have real signal to carry forward
        if stats_have_signal(carry):
            for m in range(last_minute + 1, minute):
                _insert_snapshot_row(
                    cur, match_id, m, (prev["home_goals"], prev["away_goals"]), carry
                )
    _insert_snapshot_row(cur, match_id, minute, goals, stats)
    return True


def _repair_blank_chart_from_events(
    client: ApiFootballClient,
    cur,
    *,
    match_id: int,
    fixture_id: int,
    home_name: str,
    away_name: str,
    elapsed: int,
    goals: tuple[int, int],
    critical: bool = False,
) -> str | None:
    """Rebuild zero-only charts from events (common in lower leagues)."""
    if not _series_is_blank(cur, match_id):
        return None
    if not api_budget.can_request(1, critical=critical):
        return None
    try:
        _throttle_stats_request()
        events = parse_events(
            client.fixture_events(int(fixture_id), critical=critical),
            home_name,
            away_name,
        )
        if events:
            _replace_events(cur, match_id, events)
        series = synthesize_snapshots_from_events(events or [], elapsed, goals)
        if series and stats_have_signal(series[-1]["stats"]):
            _replace_snapshot_series(cur, match_id, series)
            try:
                cur.execute(
                    "UPDATE matches SET chart_source=%s WHERE id=%s",
                    ("events", match_id),
                )
            except Exception:
                pass
            return "events"
    except Exception:
        return None
    return None


_NAME_STOPWORDS = {
    "fc",
    "cf",
    "sc",
    "afc",
    "club",
    "atletico",
    "atlético",
    "de",
    "da",
    "do",
    "la",
    "el",
    "the",
    "ii",
    "iii",
    "res",
    "reserves",
    "women",
    "w",
    "u17",
    "u18",
    "u19",
    "u20",
    "u21",
    "u23",
}


def _norm_name(name: str) -> str:
    text = (name or "").lower()
    for ch in ("fc", "cf", "sc", "club", "atletico", "atlético", "de", "the"):
        text = text.replace(ch, " ")
    return " ".join(text.split())


def _name_tokens(name: str) -> set[str]:
    return {
        t
        for t in _norm_name(name).split()
        if t and t not in _NAME_STOPWORDS and len(t) > 1
    }


def _names_match(a: str, b: str) -> bool:
    """Strict-enough team name match (avoids 'II' / single weak token collisions)."""
    na, nb = _norm_name(a), _norm_name(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    # Substring only when both sides are meaningful (not "ii" alone)
    if min(len(na), len(nb)) >= 6 and (na in nb or nb in na):
        return True
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return False
    inter = ta & tb
    if len(inter) >= 2:
        return True
    if len(inter) == 1:
        token = next(iter(inter))
        # One shared token must be distinctive
        return len(token) >= 5
    return False


def _fotmob_stats_fallback(home_name: str, away_name: str) -> dict | None:
    try:
        for item in fotmob.fetch_live_matches():
            if _names_match(item.get("home_name", ""), home_name) and _names_match(
                item.get("away_name", ""), away_name
            ):
                detail = fotmob.fetch_match_bundle(int(item["fixture_id"]))
                stats = detail.get("stats")
                if stats_have_signal(stats):
                    return stats
    except Exception:
        return None
    return None


def _throttle_stats_request():
    """Respect API-Football free-tier ~10 requests/minute."""
    global _last_stats_fetch_at
    gap = float(getattr(Config, "API_STATS_GAP_SECONDS", 7))
    wait = gap - (time.time() - _last_stats_fetch_at)
    if wait > 0:
        time.sleep(wait)
    _last_stats_fetch_at = time.time()


def _parse_kickoff(value: str | None):
    """Parse API kickoff (UTC ISO) into Asia/Bangkok naive DATETIME."""
    return parse_api_datetime(value)


def _resolve_live_elapsed(
    status_short: str,
    elapsed_raw,
    *,
    periods: dict | None = None,
    kickoff_dt=None,
    prev_elapsed: int | None = None,
    snap_max: int | None = None,
) -> int:
    """Best-effort match clock when API-Football sends elapsed=null.

    Some leagues (esp. women's / lower) return status 1H/2H with null elapsed.
    Prefer real API minutes, then period timestamps, kickoff estimate, previous
    clock / snapshot minute — never clobber a known clock with 0.
    """
    from datetime import datetime, timezone

    status = (status_short or "LIVE").upper()
    prev = max(0, int(prev_elapsed or 0))
    snap = max(0, int(snap_max or 0))

    api_elapsed = None
    if elapsed_raw is not None and str(elapsed_raw).strip() not in {"", "null", "None"}:
        try:
            api_elapsed = int(float(elapsed_raw))
        except (TypeError, ValueError):
            api_elapsed = None

    candidates: list[int] = []
    if api_elapsed is not None and api_elapsed > 0:
        candidates.append(api_elapsed)

    now_utc = datetime.now(timezone.utc)
    periods = periods or {}
    first = periods.get("first")
    second = periods.get("second")
    try:
        if first and status in {"1H", "LIVE", "INT"}:
            started = datetime.fromtimestamp(int(first), tz=timezone.utc)
            mins = int((now_utc - started).total_seconds() // 60)
            if 0 < mins <= 70:
                candidates.append(min(45, max(1, mins)))
        if second and status in {"2H", "ET", "BT", "P"}:
            started = datetime.fromtimestamp(int(second), tz=timezone.utc)
            mins = int((now_utc - started).total_seconds() // 60)
            if mins >= 0:
                candidates.append(min(125, max(46, 45 + mins)))
    except Exception:
        pass

    if kickoff_dt is not None:
        try:
            from app.timeutil import app_tz

            kd = kickoff_dt
            if getattr(kd, "tzinfo", None) is None:
                kd = kd.replace(tzinfo=app_tz()).astimezone(timezone.utc)
            else:
                kd = kd.astimezone(timezone.utc)
            delta = (now_utc - kd).total_seconds() / 60.0
            # Ignore placeholder kickoffs (midnight / hours off)
            if 0 <= delta <= 130:
                if status in {"1H", "LIVE", "INT"}:
                    candidates.append(min(45, max(1, int(delta))))
                elif status == "HT":
                    candidates.append(45)
                elif status == "2H":
                    second_half = delta - 60  # ~45' + ~15' break
                    candidates.append(min(90, max(46, int(45 + max(0, second_half)))))
                elif status in {"ET", "BT", "P"}:
                    candidates.append(min(125, max(90, int(delta))))
        except Exception:
            pass

    if status == "HT":
        candidates.append(45)
    elif status == "2H" and prev <= 45:
        candidates.append(46)
    elif status in {"ET", "BT"} and prev < 90:
        candidates.append(90)

    if snap > 0:
        candidates.append(snap)
    if prev > 0:
        candidates.append(prev)

    if api_elapsed is not None and api_elapsed > 0:
        return api_elapsed

    if candidates:
        return max(candidates)

    # Still unknown but match is in progress — avoid sticky 0' on the board
    if status in {"1H", "LIVE", "INT"}:
        return 1
    if status == "HT":
        return 45
    if status == "2H":
        return 46
    return 0


def _upsert_match_row(cur, *, fixture_id, league_id, home_id, away_id, status, elapsed,
                      home_goals, away_goals, kickoff):
    cur.execute("SELECT id FROM matches WHERE api_fixture_id=%s", (fixture_id,))
    row = cur.fetchone()
    if row:
        match_id = row["id"]
        cur.execute(
            """
            UPDATE matches
            SET league_id=%s, home_team_id=%s, away_team_id=%s, status=%s, elapsed=%s,
                home_goals=%s, away_goals=%s, kickoff_at=%s, is_demo=0,
                last_synced_at=NOW()
            WHERE id=%s
            """,
            (
                league_id, home_id, away_id, status, elapsed,
                home_goals, away_goals, kickoff, match_id,
            ),
        )
        return match_id

    cur.execute(
        """
        INSERT INTO matches
        (api_fixture_id, league_id, home_team_id, away_team_id, status, elapsed,
         home_goals, away_goals, kickoff_at, is_demo, last_synced_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,0,NOW())
        """,
        (
            fixture_id, league_id, home_id, away_id, status, elapsed,
            home_goals, away_goals, kickoff,
        ),
    )
    return cur.lastrowid


def _write_legacy(cur, *, minute, home_name, away_name, league, goals, stats, status):
    # Skip duplicate rows (same match + minute + identical D.Att) that bloat tb_data
    cur.execute(
        """
        SELECT id FROM tb_data
        WHERE home_name=%s AND away_name=%s AND time_inplay=%s AND date=%s
          AND dang_attacks_home=%s AND dang_attacks_away=%s
        LIMIT 1
        """,
        (
            home_name,
            away_name,
            str(minute),
            app_now().strftime("%Y-%m-%d"),
            str(stats["home"]["dangerous_attacks"]),
            str(stats["away"]["dangerous_attacks"]),
        ),
    )
    if cur.fetchone():
        return
    cur.execute(
        """
        INSERT INTO tb_data
        (time_inplay, home_name, away_name, league, home_goals, away_goals,
         attacks_home, attacks_away, dang_attacks_home, dang_attacks_away,
         shot_on_home, shot_on_away, shot_off_home, shot_off_away,
         corners_home, corners_away, yellow_cards_home, yellow_cards_away,
         red_cards_home, red_cards_away, status, date)
        VALUES
        (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """,
        (
            str(minute),
            home_name,
            away_name,
            league,
            str(goals[0]),
            str(goals[1]),
            str(stats["home"]["attacks"]),
            str(stats["away"]["attacks"]),
            str(stats["home"]["dangerous_attacks"]),
            str(stats["away"]["dangerous_attacks"]),
            str(stats["home"]["shot_on"]),
            str(stats["away"]["shot_on"]),
            str(stats["home"]["shot_off"]),
            str(stats["away"]["shot_off"]),
            str(stats["home"]["corners"]),
            str(stats["away"]["corners"]),
            str(stats["home"]["yellow"]),
            str(stats["away"]["yellow"]),
            str(stats["home"]["red"]),
            str(stats["away"]["red"]),
            status,
            app_now().strftime("%Y-%m-%d"),
        ),
    )


def _retire_demo_matches(cur):
    cur.execute(
        """
        UPDATE matches
        SET status='FT', last_synced_at=NOW()
        WHERE is_demo=1 AND status <> 'FT'
        """
    )


def _mark_match_finished(cur, match_id: int, elapsed: int | None = None, note: str = "archived"):
    cur.execute(
        """
        UPDATE matches
        SET status='FT',
            elapsed=COALESCE(%s, elapsed),
            finished_at=COALESCE(finished_at, NOW()),
            archive_note=%s,
            last_synced_at=NOW()
        WHERE id=%s
        """,
        (elapsed, note[:80], match_id),
    )


def _archive_match(client: ApiFootballClient, cur, row: dict, *, critical: bool = True) -> str:
    """Pull final stats/events then keep the match as FT history in DB."""
    match_id = row["id"]
    fixture_id = row.get("api_fixture_id")
    home_name = row.get("home_name") or "Home"
    away_name = row.get("away_name") or "Away"
    goals = (row.get("home_goals") or 0, row.get("away_goals") or 0)
    elapsed = int(row.get("elapsed") or 90)

    if not fixture_id:
        _mark_match_finished(cur, match_id, elapsed, "archived-no-fixture")
        return "no-fixture"

    # Already has chart signal + events → mark FT without more API calls.
    cur.execute(
        """
        SELECT
          (SELECT COUNT(*) FROM match_snapshots s WHERE s.match_id=%s) AS snaps,
          (SELECT COALESCE(SUM(s.dang_attacks_home + s.dang_attacks_away +
               s.shot_on_home + s.shot_on_away), 0)
           FROM match_snapshots s WHERE s.match_id=%s) AS sig,
          (SELECT COUNT(*) FROM match_events e WHERE e.match_id=%s) AS evs
        """,
        (match_id, match_id, match_id),
    )
    probe = cur.fetchone() or {}
    if int(probe.get("snaps") or 0) >= 3 and int(probe.get("sig") or 0) > 0:
        if int(probe.get("evs") or 0) > 0 or not api_budget.can_request(1, critical=critical):
            _mark_match_finished(cur, match_id, max(elapsed, 90), "archived:local")
            return "local"

    prev_row = _latest_snapshot(cur, match_id)
    prev_stats = _row_to_stats(prev_row) if prev_row else None
    stats, src = _resolve_api_stats(
        client,
        int(fixture_id),
        home_name,
        away_name,
        prev_stats,
        elapsed,
        goals,
        cur=cur,
        match_id=match_id,
        critical=critical,
    )
    if src != "events" and stats_have_signal(stats):
        _save_snapshot(cur, match_id, elapsed, goals, stats)

    # Persist events for history timeline only when missing
    try:
        if src != "events" and int(probe.get("evs") or 0) == 0:
            if api_budget.can_request(1, critical=critical):
                _throttle_stats_request()
                events = parse_events(
                    client.fixture_events(int(fixture_id), critical=critical),
                    home_name,
                    away_name,
                )
                if events:
                    _replace_events(cur, match_id, events)
    except Exception:
        pass

    _mark_match_finished(cur, match_id, max(elapsed, 90), f"archived:{src}")
    return src


def _archive_finished_matches(client: ApiFootballClient, cur, active_fixture_ids: set[int]) -> dict:
    """When matches leave the live feed, archive full history instead of dropping them."""
    archive_limit = max(0, int(getattr(Config, "API_ARCHIVE_PER_SYNC", 2)))
    if archive_limit == 0:
        return {"archived": 0, "sources": {}, "deferred": True}

    if active_fixture_ids:
        placeholders = ",".join(["%s"] * len(active_fixture_ids))
        cur.execute(
            f"""
            SELECT m.id, m.api_fixture_id, m.elapsed, m.home_goals, m.away_goals,
                   th.name AS home_name, ta.name AS away_name
            FROM matches m
            JOIN teams th ON th.id = m.home_team_id
            JOIN teams ta ON ta.id = m.away_team_id
            WHERE m.is_demo=0
              AND m.status IN ('LIVE','1H','2H','HT','ET','BT','P','INT')
              AND (m.api_fixture_id IS NULL OR m.api_fixture_id NOT IN ({placeholders}))
            ORDER BY m.id DESC
            LIMIT %s
            """,
            tuple(active_fixture_ids) + (archive_limit,),
        )
    else:
        cur.execute(
            """
            SELECT m.id, m.api_fixture_id, m.elapsed, m.home_goals, m.away_goals,
                   th.name AS home_name, ta.name AS away_name
            FROM matches m
            JOIN teams th ON th.id = m.home_team_id
            JOIN teams ta ON ta.id = m.away_team_id
            WHERE m.is_demo=0
              AND m.status IN ('LIVE','1H','2H','HT','ET','BT','P','INT')
            ORDER BY m.id DESC
            LIMIT %s
            """,
            (archive_limit,),
        )
    rows = cur.fetchall()
    archived = 0
    sources: dict[str, int] = {}
    for row in rows:
        src = _archive_match(client, cur, row, critical=True)
        sources[src] = sources.get(src, 0) + 1
        archived += 1
    return {"archived": archived, "sources": sources}


def backfill_history_archives(limit: int = 20) -> dict:
    """Finalize existing FT/incomplete matches so history charts are complete."""
    client = ApiFootballClient()
    done = 0
    sources: dict[str, int] = {}
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            SELECT m.id, m.api_fixture_id, m.elapsed, m.home_goals, m.away_goals, m.status,
                   th.name AS home_name, ta.name AS away_name,
                   (SELECT COUNT(*) FROM match_snapshots s WHERE s.match_id=m.id) AS snaps,
                   (SELECT COALESCE(SUM(s.dang_attacks_home + s.dang_attacks_away +
                        s.shot_on_home + s.shot_on_away),0)
                    FROM match_snapshots s WHERE s.match_id=m.id) AS sig
            FROM matches m
            JOIN teams th ON th.id = m.home_team_id
            JOIN teams ta ON ta.id = m.away_team_id
            WHERE m.is_demo=0
              AND m.api_fixture_id IS NOT NULL
              AND (
                    m.status IN ('FT','AET','PEN')
                    OR m.finished_at IS NOT NULL
                  )
              AND (
                    (SELECT COUNT(*) FROM match_snapshots s WHERE s.match_id=m.id) < 5
                    OR (SELECT COALESCE(SUM(s.dang_attacks_home + s.dang_attacks_away +
                         s.shot_on_home + s.shot_on_away),0)
                        FROM match_snapshots s WHERE s.match_id=m.id) = 0
                    OR (SELECT COUNT(*) FROM match_events e WHERE e.match_id=m.id) = 0
                  )
            ORDER BY m.id DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cur.fetchall()
        for row in rows:
            # temporarily treat as archivable
            src = _archive_match(client, cur, row)
            sources[src] = sources.get(src, 0) + 1
            done += 1
    log_sync("history-backfill", "ok", f"backfilled={done}, sources={sources}")
    return {"ok": True, "backfilled": done, "sources": sources}


def _replace_events(cur, match_id: int, events: list[dict]):
    cur.execute("DELETE FROM match_events WHERE match_id=%s", (match_id,))
    for ev in events[:40]:
        cur.execute(
            """
            INSERT INTO match_events (match_id, minute, team_side, event_type, detail, player_name)
            VALUES (%s,%s,%s,%s,%s,%s)
            """,
            (
                match_id,
                ev.get("minute") or 0,
                ev.get("team_side") or "home",
                (ev.get("event_type") or "Event")[:40],
                (ev.get("detail") or "")[:120],
                (ev.get("player_name") or "")[:120],
            ),
        )


def sync_from_fotmob() -> dict:
    live = fotmob.fetch_live_matches()
    # Keep request volume reasonable while covering active boards
    live = live[:30]
    active_ids: set[int] = set()
    synced = 0

    with db_cursor(commit=True) as cur:
        _retire_demo_matches(cur)
        for item in live:
            fixture_id = item.get("fixture_id")
            if not fixture_id:
                continue
            try:
                detail = fotmob.fetch_match_bundle(int(fixture_id))
            except Exception:
                detail = {**item, "stats": {
                    "home": {"attacks": 0, "dangerous_attacks": 0, "shot_on": 0, "shot_off": 0,
                             "corners": 0, "possession": 50, "yellow": 0, "red": 0},
                    "away": {"attacks": 0, "dangerous_attacks": 0, "shot_on": 0, "shot_off": 0,
                             "corners": 0, "possession": 50, "yellow": 0, "red": 0},
                }, "events": []}

            league_id = _upsert_league(
                cur, detail.get("league_id"), detail.get("league_name") or item["league_name"],
                detail.get("country") or item.get("country"), None,
            )
            home_id = _upsert_team(
                cur, detail.get("home_id"), detail.get("home_name"), detail.get("home_logo"),
            )
            away_id = _upsert_team(
                cur, detail.get("away_id"), detail.get("away_name"), detail.get("away_logo"),
            )
            goals = (detail.get("home_goals") or 0, detail.get("away_goals") or 0)
            elapsed = int(detail.get("elapsed") or item.get("elapsed") or 0)
            status = detail.get("status") or item.get("status") or "LIVE"
            match_id = _upsert_match_row(
                cur,
                fixture_id=int(fixture_id),
                league_id=league_id,
                home_id=home_id,
                away_id=away_id,
                status=status,
                elapsed=elapsed,
                home_goals=goals[0],
                away_goals=goals[1],
                kickoff=_parse_kickoff(detail.get("kickoff") or item.get("kickoff")),
            )
            stats = detail.get("stats")
            _save_snapshot(cur, match_id, elapsed, goals, stats)
            _replace_events(cur, match_id, detail.get("events") or [])
            _write_legacy(
                cur,
                minute=elapsed,
                home_name=detail.get("home_name"),
                away_name=detail.get("away_name"),
                league=detail.get("league_name"),
                goals=goals,
                stats=stats,
                status=status,
            )
            active_ids.add(int(fixture_id))
            synced += 1
            try:
                cur.connection.commit()
            except Exception:
                pass
        # Only archive when the feed actually returned live fixtures.
        # An empty payload (outage / timezone gap) must not FT every live row.
        if active_ids:
            placeholders = ",".join(["%s"] * len(active_ids))
            cur.execute(
                f"""
                UPDATE matches
                SET status='FT',
                    finished_at=COALESCE(finished_at, NOW()),
                    archive_note='fotmob-archived',
                    last_synced_at=NOW()
                WHERE is_demo=0
                  AND status IN ('LIVE','1H','2H','HT','ET','BT','P','INT')
                  AND (api_fixture_id IS NULL OR api_fixture_id NOT IN ({placeholders}))
                """,
                tuple(active_ids),
            )

    log_sync("fotmob", "ok", f"Synced {synced} live fixtures")
    return {"mode": "fotmob", "matches": synced}


def sync_from_totalcorner() -> dict:
    """Scrape TotalCorner /match/today and persist live matches, upcoming list, and odds to MySQL."""
    data = totalcorner.fetch_today_matches()
    live = data.get("live") or []
    upcoming = data.get("upcoming") or []
    finished = data.get("finished") or []
    odds_by_fixture = data.get("odds_by_fixture") or {}

    active_ids: set[int] = set()
    synced = 0
    stats_ok = 0

    with db_cursor(commit=True) as cur:
        _retire_demo_matches(cur)
        for item in live:
            fixture_id = item.get("fixture_id")
            if not fixture_id:
                continue
            league_id = _upsert_league(
                cur,
                item.get("league_id"),
                item.get("league_name") or "League",
                item.get("country") or "",
                item.get("league_logo"),
            )
            home_id = _upsert_team(cur, item.get("home_id"), item.get("home_name"), None)
            away_id = _upsert_team(cur, item.get("away_id"), item.get("away_name"), None)
            goals = (int(item.get("home_goals") or 0), int(item.get("away_goals") or 0))
            elapsed = int(item.get("elapsed") or 0)
            status = item.get("status") or "1H"
            ko_val = item.get("kickoff")
            kickoff_dt = (
                ko_val.replace(tzinfo=None)
                if hasattr(ko_val, "tzinfo")
                else _parse_kickoff(ko_val)
            )
            match_id = _upsert_match_row(
                cur,
                fixture_id=int(fixture_id),
                league_id=league_id,
                home_id=home_id,
                away_id=away_id,
                status=status,
                elapsed=elapsed,
                home_goals=goals[0],
                away_goals=goals[1],
                kickoff=kickoff_dt,
            )
            stats = item.get("stats") or {}
            if _save_snapshot(cur, match_id, elapsed, goals, stats):
                stats_ok += 1
            if item.get("events"):
                _replace_events(cur, match_id, item["events"])
            if stats_have_signal(stats):
                _write_legacy(
                    cur,
                    minute=elapsed,
                    home_name=item.get("home_name"),
                    away_name=item.get("away_name"),
                    league=item.get("league_name"),
                    goals=goals,
                    stats=stats,
                    status=status,
                )
            active_ids.add(int(fixture_id))
            synced += 1
            try:
                cur.connection.commit()
            except Exception:
                pass

        # Archive finished matches explicitly marked FT or missing from live list
        if active_ids or finished:
            if active_ids:
                placeholders = ",".join(["%s"] * len(active_ids))
                cur.execute(
                    f"""
                    UPDATE matches
                    SET status='FT',
                        finished_at=COALESCE(finished_at, NOW()),
                        archive_note='totalcorner-archived',
                        last_synced_at=NOW()
                    WHERE is_demo=0
                      AND status IN ('LIVE','1H','2H','HT','ET','BT','P','INT')
                      AND (api_fixture_id IS NULL OR api_fixture_id NOT IN ({placeholders}))
                    """,
                    tuple(active_ids),
                )
            for fitem in finished:
                fid = fitem.get("fixture_id")
                if not fid:
                    continue
                cur.execute(
                    """
                    UPDATE matches
                    SET status=%s,
                        elapsed=%s,
                        home_goals=%s,
                        away_goals=%s,
                        finished_at=COALESCE(finished_at, NOW()),
                        archive_note='totalcorner-ft',
                        last_synced_at=NOW()
                    WHERE api_fixture_id=%s
                    """,
                    (
                        fitem.get("status") or "FT",
                        int(fitem.get("elapsed") or 90),
                        int(fitem.get("home_goals") or 0),
                        int(fitem.get("away_goals") or 0),
                        int(fid),
                    ),
                )

    # Persist upcoming & odds in MySQL scrape_cache for db-only readers (Vultr)
    upcoming_payload = []
    for u in upcoming:
        ko = u.get("kickoff")
        upcoming_payload.append(
            {
                "fixture_id": u["fixture_id"],
                "status": "NS",
                "league": u.get("league_name") or "League",
                "country": u.get("country") or "",
                "home_name": u.get("home_name") or "Home",
                "away_name": u.get("away_name") or "Away",
                "home_logo": None,
                "away_logo": None,
                "kickoff_at": format_dt(ko, with_tz=True) if ko else (u.get("kickoff_time_str") or ""),
                "kickoff_ts": ko.timestamp() if ko else 0.0,
                "source": "totalcorner",
                "odds": u.get("odds"),
            }
        )
    set_scrape_cache("totalcorner_upcoming", upcoming_payload)
    set_scrape_cache("totalcorner_odds", {str(k): v for k, v in odds_by_fixture.items()})
    set_scrape_cache(
        "totalcorner_heartbeat",
        {
            "live": synced,
            "upcoming": len(upcoming_payload),
            "finished": len(finished),
            "snapshots": stats_ok,
            "at": format_dt(app_now(), with_tz=True),
        },
    )

    log_sync("totalcorner", "ok", f"Synced {synced} live, {len(upcoming_payload)} upcoming, snapshots={stats_ok}")
    return {
        "mode": "totalcorner",
        "matches": synced,
        "upcoming": len(upcoming_payload),
        "snapshots": stats_ok,
    }


def _replace_snapshot_series(cur, match_id: int, series: list[dict]):
    cur.execute("DELETE FROM match_snapshots WHERE match_id=%s", (match_id,))
    for row in series:
        _insert_snapshot_row(
            cur,
            match_id,
            int(row["minute"]),
            (row["home_goals"], row["away_goals"]),
            row["stats"],
        )


def _resolve_api_stats(
    client: ApiFootballClient,
    fixture_id: int,
    home_name: str,
    away_name: str,
    prev_stats: dict | None,
    elapsed: int,
    goals: tuple[int, int],
    cur=None,
    match_id: int | None = None,
    *,
    critical: bool = False,
) -> tuple[dict, str]:
    """Fetch stats with throttle + fallbacks. Never returns poison zeros if prior data exists."""
    if not api_budget.can_request(1, critical=critical):
        if prev_stats and stats_have_signal(prev_stats):
            return prev_stats, "budget"
        return empty_stats(), "budget"

    try:
        _throttle_stats_request()
        stats = extract_team_stats(
            client.fixture_statistics(fixture_id, critical=critical),
            home_name=home_name,
            away_name=away_name,
        )
        if stats_have_signal(stats):
            return stats, "api-football"
    except ApiFootballBudgetError:
        if prev_stats and stats_have_signal(prev_stats):
            return prev_stats, "budget"
        return empty_stats(), "budget"
    except ApiFootballError:
        pass
    except Exception:
        pass

    fb = _fotmob_stats_fallback(home_name, away_name)
    if stats_have_signal(fb):
        return fb, "fotmob-fallback"

    if prev_stats and stats_have_signal(prev_stats):
        return prev_stats, "cache"

    # Last resort: synthesize chart from match events (lower leagues often lack stats).
    # Never overwrite a match that already has real corners/shots-off series.
    has_real_series = False
    if cur is not None and match_id is not None:
        cur.execute(
            """
            SELECT MAX(corners_home + corners_away) AS max_cor,
                   MAX(shot_off_home + shot_off_away) AS max_soff
            FROM match_snapshots WHERE match_id=%s
            """,
            (match_id,),
        )
        probe = cur.fetchone() or {}
        has_real_series = int(probe.get("max_cor") or 0) > 0 or int(probe.get("max_soff") or 0) > 0
    if has_real_series and prev_stats and stats_have_signal(prev_stats):
        return prev_stats, "cache"

    if not api_budget.can_request(1, critical=critical):
        return (prev_stats or empty_stats()), "budget"

    try:
        _throttle_stats_request()
        raw_events = client.fixture_events(fixture_id, critical=critical)
        events = parse_events(raw_events, home_name, away_name)
        if cur is not None and match_id is not None and events:
            _replace_events(cur, match_id, events)
        if has_real_series:
            return (prev_stats or empty_stats()), "cache"
        series = synthesize_snapshots_from_events(events, elapsed, goals)
        if series and stats_have_signal(series[-1]["stats"]):
            if cur is not None and match_id is not None:
                _replace_snapshot_series(cur, match_id, series)
            return series[-1]["stats"], "events"
    except ApiFootballBudgetError:
        return (prev_stats or empty_stats()), "budget"
    except Exception:
        pass

    return empty_stats(), "empty"


def _pick_stats_indices(
    total: int,
    max_stats: int,
    offset: int,
    priority: set[int] | None = None,
) -> set[int]:
    """Round-robin slots, always reserving room for watchlist priority indices."""
    if total <= 0 or max_stats <= 0:
        return set()
    slots: set[int] = set()
    for idx in sorted(priority or set()):
        if 0 <= idx < total:
            slots.add(idx)
        if len(slots) >= max_stats:
            return slots
    take = min(max_stats, total)
    i = 0
    while len(slots) < take and i < total * 2:
        slots.add((offset + i) % total)
        i += 1
    return slots


def sync_from_api_football() -> dict:
    global _stats_rr_offset
    from app.services.watchlist import watchlist_fixture_ids

    client = ApiFootballClient()
    fixtures = client.live_fixtures()
    # Soft budget: 1 live call + up to N stats (+ cheap same-minute skips)
    max_stats = int(getattr(Config, "API_STATS_PER_SYNC", 4))
    active_ids: set[int] = set()
    synced = 0
    stats_ok = 0
    stats_fetched = 0
    sources: dict[str, int] = {}
    watched = watchlist_fixture_ids()
    priority = {
        idx
        for idx, item in enumerate(fixtures)
        if (item.get("fixture") or {}).get("id") in watched
    }
    stats_slots = _pick_stats_indices(
        len(fixtures), max_stats, _stats_rr_offset, priority=priority
    )
    if fixtures:
        _stats_rr_offset = (_stats_rr_offset + max_stats) % max(len(fixtures), 1)

    with db_cursor(commit=True) as cur:
        _retire_demo_matches(cur)
        for idx, item in enumerate(fixtures):
            fixture = item.get("fixture", {})
            league = item.get("league", {})
            teams = item.get("teams", {})
            goals = item.get("goals", {})
            status_obj = fixture.get("status") or {}
            status_short = status_obj.get("short") or "LIVE"
            fixture_id = fixture.get("id")
            if not fixture_id:
                continue

            home_name = teams.get("home", {}).get("name") or "Home"
            away_name = teams.get("away", {}).get("name") or "Away"
            league_id = _upsert_league(
                cur, league.get("id"), league.get("name") or "Unknown",
                league.get("country"), league.get("logo"),
            )
            home_id = _upsert_team(
                cur, teams.get("home", {}).get("id"), home_name, teams.get("home", {}).get("logo"),
            )
            away_id = _upsert_team(
                cur, teams.get("away", {}).get("id"), away_name, teams.get("away", {}).get("logo"),
            )
            home_goals = goals.get("home") or 0
            away_goals = goals.get("away") or 0
            kickoff = _parse_kickoff(fixture.get("date"))

            cur.execute(
                "SELECT id, elapsed FROM matches WHERE api_fixture_id=%s",
                (fixture_id,),
            )
            prev_match = cur.fetchone()
            prev_elapsed = int(prev_match["elapsed"] or 0) if prev_match else 0
            snap_max = 0
            if prev_match:
                cur.execute(
                    "SELECT MAX(minute) AS m FROM match_snapshots WHERE match_id=%s",
                    (prev_match["id"],),
                )
                snap_max = int((cur.fetchone() or {}).get("m") or 0)

            elapsed = _resolve_live_elapsed(
                status_short,
                status_obj.get("elapsed"),
                periods=fixture.get("periods") or {},
                kickoff_dt=kickoff,
                prev_elapsed=prev_elapsed,
                snap_max=snap_max,
            )

            match_id = _upsert_match_row(
                cur,
                fixture_id=fixture_id,
                league_id=league_id,
                home_id=home_id,
                away_id=away_id,
                status=status_short,
                elapsed=elapsed,
                home_goals=home_goals,
                away_goals=away_goals,
                kickoff=kickoff,
            )

            prev_row = _latest_snapshot(cur, match_id)
            prev_stats = _row_to_stats(prev_row) if prev_row else None
            # Drop poisoned zero-only "prev" so fallbacks can rebuild
            if prev_stats and not stats_have_signal(prev_stats):
                prev_stats = None
            blank_series = _series_is_blank(cur, match_id)

            minute = int(elapsed or 0)
            same_minute = bool(prev_row and int(prev_row.get("minute") or -1) == minute)
            want_stats = (idx in stats_slots and not same_minute) or blank_series
            if want_stats and api_budget.can_request(1, critical=blank_series):
                stats, src = _resolve_api_stats(
                    client,
                    int(fixture_id),
                    home_name,
                    away_name,
                    prev_stats,
                    minute,
                    (home_goals, away_goals),
                    cur=cur,
                    match_id=match_id,
                    critical=blank_series,
                )
                if src == "api-football":
                    stats_fetched += 1
            elif same_minute and prev_stats and stats_have_signal(prev_stats) and not blank_series:
                # Minute unchanged → reuse snapshot (score already updated above)
                stats, src = prev_stats, "same-minute"
            else:
                # Score-only / deferred; keep last known chart stats
                stats, src = (prev_stats or empty_stats()), "deferred"

            # Blank chart + goals/events available → force event synthesis repair
            if blank_series and src not in {"events", "api-football", "fotmob-fallback"}:
                repaired = _repair_blank_chart_from_events(
                    client,
                    cur,
                    match_id=match_id,
                    fixture_id=int(fixture_id),
                    home_name=home_name,
                    away_name=away_name,
                    elapsed=minute,
                    goals=(home_goals, away_goals),
                    critical=True,
                )
                if repaired:
                    src = repaired
                    prev_row = _latest_snapshot(cur, match_id)
                    prev_stats = _row_to_stats(prev_row) if prev_row else None
                    stats = prev_stats or stats

            # Persist chart quality source (skip transient same-minute noise)
            if src in {"api-football", "fotmob-fallback", "events", "empty"} or (
                src == "cache" and not same_minute
            ):
                try:
                    cur.execute(
                        "UPDATE matches SET chart_source=%s WHERE id=%s",
                        (str(src)[:40], match_id),
                    )
                except Exception:
                    pass

            sources[src] = sources.get(src, 0) + 1
            # events source already wrote full series
            if src != "events":
                if _save_snapshot(cur, match_id, minute, (home_goals, away_goals), stats):
                    stats_ok += 1
            elif stats_have_signal(stats):
                stats_ok += 1
            if stats_have_signal(stats):
                _write_legacy(
                    cur,
                    minute=minute,
                    home_name=home_name,
                    away_name=away_name,
                    league=league.get("name"),
                    goals=(home_goals, away_goals),
                    stats=stats,
                    status=status_short,
                )
            active_ids.add(int(fixture_id))
            synced += 1
            # Commit per fixture so row locks aren't held across the
            # next fixture's network fetch / throttle sleep
            try:
                cur.connection.commit()
            except Exception:
                pass
        archive_info = _archive_finished_matches(client, cur, active_ids)

    budget = api_budget.snapshot()
    msg = (
        f"Synced {synced} live fixtures, snapshots={stats_ok}, stats_api={stats_fetched}, "
        f"sources={sources}, archived={archive_info}, budget={budget['used']}/{budget['limit']}"
    )
    log_sync("api-football", "ok", msg)
    return {
        "mode": "api-football",
        "matches": synced,
        "snapshots": stats_ok,
        "stats_fetched": stats_fetched,
        "sources": sources,
        "archived": archive_info,
        "budget": budget,
    }


def sync_live_matches(force: bool = False) -> dict:
    """Main sync entry with simple rate limit."""
    global _last_sync_at, _last_sync_result

    now = time.time()
    min_gap = max(15, Config.SYNC_INTERVAL_SECONDS // 2)
    if not force and _last_sync_at and (now - _last_sync_at) < min_gap:
        return {**get_last_sync(), "skipped": True}

    # One sync at a time (scheduler + manual button can overlap)
    if not _sync_lock.acquire(blocking=False):
        return {**get_last_sync(), "skipped": True, "busy": True}
    try:
        return _sync_live_matches_locked(force)
    finally:
        _sync_lock.release()


def _sync_live_matches_locked(force: bool) -> dict:
    global _last_sync_at, _last_sync_result

    source = Config.data_source()
    if source == "db-only":
        from app.db import get_scrape_cache

        hb, _ = get_scrape_cache("totalcorner_heartbeat")
        live_count = int((hb or {}).get("live") or 0)
        return {**get_last_sync(), "mode": "db-only", "ok": True, "reader": True, "matches": live_count}
    try:
        if source == "demo":
            count = seed_demo_matches(force=False)
            result = {"mode": "demo", "matches": count, "ok": True}
        elif source == "totalcorner":
            result = {**sync_from_totalcorner(), "ok": True}
        elif source == "api-football":
            result = {**sync_from_api_football(), "ok": True}
        else:
            result = {**sync_from_fotmob(), "ok": True}
    except Exception as exc:
        if source == "totalcorner":
            log_sync(source, "error", str(exc))
            raise
        # Fallback chain: fotmob -> demo only if explicitly allowed
        if source != "demo":
            try:
                result = {**sync_from_fotmob(), "ok": True, "warning": str(exc)}
            except Exception as exc2:
                if Config.ALLOW_DEMO_FALLBACK:
                    count = seed_demo_matches(force=False)
                    result = {
                        "mode": "demo",
                        "matches": count,
                        "ok": True,
                        "warning": f"{exc} | {exc2}",
                    }
                else:
                    log_sync(source, "error", str(exc2))
                    raise
        else:
            raise

    # Evaluate Soccer789-style alert conditions after a real sync
    if not result.get("skipped"):
        try:
            from app.services.conditions import evaluate_live_conditions

            alert_info = evaluate_live_conditions()
            result["alerts"] = alert_info
        except Exception as exc:
            result["alerts"] = {"ok": False, "error": str(exc)}

    _last_sync_at = time.time()
    _last_sync_result = result
    return result


def ensure_seeded():
    sync_live_matches(force=True)
