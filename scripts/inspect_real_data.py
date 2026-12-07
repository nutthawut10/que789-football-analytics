from app.db import db_cursor

with db_cursor() as cur:
    cur.execute(
        """
        SELECT m.id, m.status, m.archive_note,
               th.name AS home_name, ta.name AS away_name,
               (SELECT COUNT(*) FROM match_snapshots s WHERE s.match_id=m.id) AS snaps,
               (SELECT MAX(dang_attacks_home + dang_attacks_away)
                  FROM match_snapshots s WHERE s.match_id=m.id) AS max_da,
               (SELECT MAX(corners_home + corners_away)
                  FROM match_snapshots s WHERE s.match_id=m.id) AS max_cor,
               (SELECT MAX(shot_off_home + shot_off_away)
                  FROM match_snapshots s WHERE s.match_id=m.id) AS max_soff,
               (SELECT MAX(shot_on_home + shot_on_away)
                  FROM match_snapshots s WHERE s.match_id=m.id) AS max_son
        FROM matches m
        JOIN teams th ON th.id = m.home_team_id
        JOIN teams ta ON ta.id = m.away_team_id
        WHERE m.is_demo = 0
          AND (m.status IN ('FT','AET','PEN') OR m.finished_at IS NOT NULL)
        ORDER BY m.id DESC
        LIMIT 40
        """
    )
    rows = cur.fetchall()

print(f"ft_rows={len(rows)}")
for r in rows:
    kind = "SYNTH" if (r["archive_note"] == "forward-sample" or (int(r["max_cor"] or 0) == 0 and int(r["max_soff"] or 0) == 0)) else "REAL"
    print(
        f"{kind} id={r['id']} snaps={r['snaps']} da={r['max_da']} cor={r['max_cor']} "
        f"son={r['max_son']} soff={r['max_soff']} note={r['archive_note']} "
        f"{r['home_name']} vs {r['away_name']}"
    )

with db_cursor() as cur:
    cur.execute("SELECT COUNT(*) AS n FROM tb_data")
    print("tb_data", cur.fetchone())
    cur.execute(
        """
        SELECT status, COUNT(*) n FROM matches
        WHERE is_demo=0
        GROUP BY status
        """
    )
    print("status", cur.fetchall())
