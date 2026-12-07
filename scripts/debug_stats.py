import json
import sys

import requests

sys.path.insert(0, r"z:\Share Folder\Source Code\football")
sys.stdout.reconfigure(encoding="utf-8")

from app.config import Config
from app.db import db_cursor
from app.services.api_football import extract_team_stats

h = {"x-apisports-key": Config.API_FOOTBALL_KEY}

with db_cursor() as cur:
    cur.execute(
        """
        SELECT id, api_fixture_id, home_goals, away_goals, elapsed, status, is_demo
        FROM matches
        ORDER BY id DESC
        LIMIT 10
        """
    )
    matches = cur.fetchall()
    print("matches:")
    for m in matches:
        print(m)
        cur.execute(
            """
            SELECT minute, dang_attacks_home, dang_attacks_away, shot_on_home, shot_on_away,
                   shot_off_home, shot_off_away, attacks_home, attacks_away, possession_home
            FROM match_snapshots
            WHERE match_id=%s
            ORDER BY minute
            """,
            (m["id"],),
        )
        snaps = cur.fetchall()
        print("  snaps", len(snaps))
        if snaps:
            print("  first", snaps[0])
            print("  last", snaps[-1])

print("\n--- API probe ---")
for m in matches:
    fid = m["api_fixture_id"]
    if not fid:
        continue
    s = requests.get(
        "https://v3.football.api-sports.io/fixtures/statistics",
        headers=h,
        params={"fixture": fid},
        timeout=30,
    ).json()
    print("fixture", fid, "results", s.get("results"), "errors", s.get("errors"))
    mapped = extract_team_stats(s.get("response") or [])
    print(" mapped", mapped)
    for block in s.get("response") or []:
        print(" team", block.get("team", {}).get("name"))
        for row in block.get("statistics") or []:
            print("  ", row.get("type"), "=", row.get("value"))
