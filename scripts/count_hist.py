import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from app.db import db_cursor

with db_cursor() as cur:
    cur.execute(
        "SELECT COUNT(*) AS c FROM matches WHERE is_demo=0 AND status IN ('FT','AET','PEN')"
    )
    print("ft", cur.fetchone()["c"])
    cur.execute("SELECT COUNT(*) AS c FROM match_snapshots")
    print("snaps", cur.fetchone()["c"])
    cur.execute(
        """
        SELECT m.id,
          (SELECT COUNT(*) FROM match_snapshots s WHERE s.match_id=m.id) AS snaps
        FROM matches m
        WHERE m.is_demo=0 AND m.status IN ('FT','AET','PEN')
        ORDER BY snaps DESC LIMIT 10
        """
    )
    print("top", cur.fetchall())
