"""Re-fetch statistics / synthesize charts for matches with empty snapshots."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from app.config import Config
from app.db import db_cursor
from app.services.api_football import (
    ApiFootballClient,
    extract_team_stats,
    parse_events,
    stats_have_signal,
    synthesize_snapshots_from_events,
)
from app.services.sync import (
    _fotmob_stats_fallback,
    _replace_events,
    _replace_snapshot_series,
    _save_snapshot,
)


def main():
    client = ApiFootballClient()
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT m.id, m.api_fixture_id, m.elapsed, m.home_goals, m.away_goals,
                   th.name AS home_name, ta.name AS away_name
            FROM matches m
            JOIN teams th ON th.id = m.home_team_id
            JOIN teams ta ON ta.id = m.away_team_id
            WHERE m.is_demo = 0 AND m.api_fixture_id IS NOT NULL
            ORDER BY m.id DESC
            LIMIT 20
            """
        )
        matches = cur.fetchall()

    repaired = 0
    for m in matches:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT COALESCE(SUM(dang_attacks_home + dang_attacks_away +
                       shot_on_home + shot_on_away + shot_off_home + shot_off_away), 0) AS sig
                FROM match_snapshots WHERE match_id=%s
                """,
                (m["id"],),
            )
            signal = int(cur.fetchone()["sig"] or 0)
        if signal > 0:
            print(f"skip {m['id']} already has chart data")
            continue

        print(f"repair {m['id']} fixture={m['api_fixture_id']} {m['home_name']} vs {m['away_name']}")
        stats = None
        try:
            time.sleep(max(7, Config.API_STATS_GAP_SECONDS))
            stats = extract_team_stats(
                client.fixture_statistics(int(m["api_fixture_id"])),
                home_name=m.get("home_name"),
                away_name=m.get("away_name"),
            )
        except Exception as exc:
            print("  api stats error:", exc)

        if stats_have_signal(stats):
            with db_cursor(commit=True) as cur:
                cur.execute("DELETE FROM match_snapshots WHERE match_id=%s", (m["id"],))
                _save_snapshot(
                    cur,
                    m["id"],
                    int(m["elapsed"] or 0),
                    (m["home_goals"], m["away_goals"]),
                    stats,
                )
            print("  saved from statistics")
            repaired += 1
            continue

        stats = _fotmob_stats_fallback(m["home_name"], m["away_name"])
        if stats_have_signal(stats):
            with db_cursor(commit=True) as cur:
                cur.execute("DELETE FROM match_snapshots WHERE match_id=%s", (m["id"],))
                _save_snapshot(
                    cur,
                    m["id"],
                    int(m["elapsed"] or 0),
                    (m["home_goals"], m["away_goals"]),
                    stats,
                )
            print("  saved from fotmob")
            repaired += 1
            continue

        try:
            time.sleep(max(7, Config.API_STATS_GAP_SECONDS))
            raw = client.fixture_events(int(m["api_fixture_id"]))
            events = parse_events(raw, m["home_name"], m["away_name"])
            series = synthesize_snapshots_from_events(
                events, int(m["elapsed"] or 90), (m["home_goals"], m["away_goals"])
            )
            if series and stats_have_signal(series[-1]["stats"]):
                with db_cursor(commit=True) as cur:
                    _replace_events(cur, m["id"], events)
                    _replace_snapshot_series(cur, m["id"], series)
                last = series[-1]["stats"]
                print(
                    "  saved from events",
                    last["home"]["dangerous_attacks"],
                    last["away"]["dangerous_attacks"],
                    "points",
                    len(series),
                )
                repaired += 1
                continue
        except Exception as exc:
            print("  events error:", exc)

        print("  still empty, skip")

    print("repaired", repaired)


if __name__ == "__main__":
    main()
