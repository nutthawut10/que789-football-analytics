"""Pinned matches — prioritized for stats sync + Live board."""

from __future__ import annotations

from app.db import db_cursor
from app.timeutil import format_dt

_ensured = False


def ensure_watchlist_table():
    """Create table once per process — avoid DDL on every request."""
    global _ensured
    if _ensured:
        return
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist (
              id INT AUTO_INCREMENT PRIMARY KEY,
              match_id INT NULL,
              api_fixture_id INT NOT NULL,
              note VARCHAR(120) NULL,
              created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
              UNIQUE KEY uq_watch_fixture (api_fixture_id),
              INDEX idx_watch_match (match_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """
        )
    _ensured = True


def list_watchlist() -> list[dict]:
    ensure_watchlist_table()
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT w.*,
                   m.status, m.elapsed, m.home_goals, m.away_goals,
                   th.name AS home_name, ta.name AS away_name,
                   lh.name AS league_name
            FROM watchlist w
            LEFT JOIN matches m ON m.id = w.match_id
            LEFT JOIN teams th ON th.id = m.home_team_id
            LEFT JOIN teams ta ON ta.id = m.away_team_id
            LEFT JOIN leagues lh ON lh.id = m.league_id
            ORDER BY w.created_at DESC
            """
        )
        rows = cur.fetchall()
    return [
        {
            "id": r["id"],
            "match_id": r.get("match_id"),
            "api_fixture_id": r["api_fixture_id"],
            "note": r.get("note"),
            "status": r.get("status"),
            "elapsed": r.get("elapsed"),
            "home_name": r.get("home_name"),
            "away_name": r.get("away_name"),
            "home_goals": r.get("home_goals"),
            "away_goals": r.get("away_goals"),
            "league": r.get("league_name"),
            "created_at": format_dt(r.get("created_at"), with_tz=True),
        }
        for r in rows
    ]


def watchlist_fixture_ids() -> set[int]:
    ensure_watchlist_table()
    with db_cursor() as cur:
        cur.execute("SELECT api_fixture_id FROM watchlist")
        return {int(r["api_fixture_id"]) for r in cur.fetchall() if r.get("api_fixture_id")}


def add_watch(match_id: int | None = None, api_fixture_id: int | None = None, note: str = "") -> dict:
    ensure_watchlist_table()
    fid = api_fixture_id
    mid = match_id
    if mid and not fid:
        with db_cursor() as cur:
            cur.execute("SELECT api_fixture_id FROM matches WHERE id=%s", (mid,))
            row = cur.fetchone()
            if row and row.get("api_fixture_id"):
                fid = int(row["api_fixture_id"])
    if not fid:
        raise ValueError("api_fixture_id or match_id with fixture required")
    if not mid:
        with db_cursor() as cur:
            cur.execute("SELECT id FROM matches WHERE api_fixture_id=%s", (fid,))
            row = cur.fetchone()
            if row:
                mid = int(row["id"])
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO watchlist (match_id, api_fixture_id, note)
            VALUES (%s,%s,%s)
            ON DUPLICATE KEY UPDATE
              match_id=COALESCE(VALUES(match_id), match_id),
              note=COALESCE(VALUES(note), note)
            """,
            (mid, int(fid), (note or "")[:120] or None),
        )
    items = [w for w in list_watchlist() if w["api_fixture_id"] == int(fid)]
    return items[0] if items else {"api_fixture_id": int(fid), "match_id": mid}


def remove_watch(*, match_id: int | None = None, api_fixture_id: int | None = None) -> bool:
    ensure_watchlist_table()
    with db_cursor(commit=True) as cur:
        if api_fixture_id:
            cur.execute("DELETE FROM watchlist WHERE api_fixture_id=%s", (int(api_fixture_id),))
        elif match_id:
            cur.execute("DELETE FROM watchlist WHERE match_id=%s", (int(match_id),))
        else:
            return False
        return cur.rowcount > 0


def is_watched(api_fixture_id: int | None = None, match_id: int | None = None) -> bool:
    ensure_watchlist_table()
    with db_cursor() as cur:
        if api_fixture_id:
            cur.execute("SELECT id FROM watchlist WHERE api_fixture_id=%s LIMIT 1", (int(api_fixture_id),))
            return bool(cur.fetchone())
        if match_id:
            cur.execute("SELECT id FROM watchlist WHERE match_id=%s LIMIT 1", (int(match_id),))
            return bool(cur.fetchone())
    return False
