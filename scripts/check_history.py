import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from app.db import db_cursor

with db_cursor() as cur:
    cur.execute("SELECT status, COUNT(*) c FROM matches GROUP BY status")
    print("by status", cur.fetchall())
    cur.execute(
        """
        SELECT m.id, m.status, m.elapsed, m.home_goals, m.away_goals,
               th.name AS h, ta.name AS a,
               (SELECT COUNT(*) FROM match_snapshots s WHERE s.match_id=m.id) AS snaps,
               (SELECT COUNT(*) FROM match_events e WHERE e.match_id=m.id) AS events
        FROM matches m
        JOIN teams th ON th.id=m.home_team_id
        JOIN teams ta ON ta.id=m.away_team_id
        WHERE m.is_demo=0
        ORDER BY m.id DESC
        LIMIT 20
        """
    )
    for r in cur.fetchall():
        print(r)
