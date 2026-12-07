from app.db import db_cursor

with db_cursor() as cur:
    cur.execute(
        """
        SELECT m.id, m.status, m.archive_note, m.elapsed,
               th.name AS home_name, ta.name AS away_name,
               (SELECT COUNT(*) FROM match_snapshots s WHERE s.match_id=m.id) AS snaps,
               (SELECT MAX(corners_home + corners_away) FROM match_snapshots s WHERE s.match_id=m.id) AS max_cor,
               (SELECT MAX(shot_off_home + shot_off_away) FROM match_snapshots s WHERE s.match_id=m.id) AS max_soff,
               (SELECT MAX(dang_attacks_home + dang_attacks_away) FROM match_snapshots s WHERE s.match_id=m.id) AS max_da
        FROM matches m
        JOIN teams th ON th.id = m.home_team_id
        JOIN teams ta ON ta.id = m.away_team_id
        WHERE m.is_demo = 0
          AND (
            m.archive_note IS NULL
            OR m.archive_note NOT LIKE 'forward-sample%%'
          )
        ORDER BY m.id
        """
    )
    print("NON_SYNTH_MATCHES")
    for r in cur.fetchall():
        print(dict(r))

with db_cursor() as cur:
    cur.execute(
        """
        SELECT time_inplay, home_name, away_name, league,
               dang_attacks_home, dang_attacks_away, shot_on_home, shot_on_away,
               shot_off_home, shot_off_away, corners_home, corners_away, status, date
        FROM tb_data
        ORDER BY id DESC
        LIMIT 8
        """
    )
    print("TB_DATA_SAMPLE")
    for r in cur.fetchall():
        print(dict(r))

with db_cursor() as cur:
    cur.execute(
        """
        SELECT home_name, away_name, COUNT(*) n,
               MAX(CAST(corners_home AS UNSIGNED)+CAST(corners_away AS UNSIGNED)) max_cor,
               MAX(CAST(dang_attacks_home AS UNSIGNED)+CAST(dang_attacks_away AS UNSIGNED)) max_da
        FROM tb_data
        GROUP BY home_name, away_name
        ORDER BY n DESC
        LIMIT 20
        """
    )
    print("TB_DATA_MATCHES")
    for r in cur.fetchall():
        print(dict(r))
