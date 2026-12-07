from app.db import db_cursor

with db_cursor() as cur:
    cur.execute(
        """
        SELECT home_name, away_name, MIN(CAST(time_inplay AS UNSIGNED)) mn,
               MAX(CAST(time_inplay AS UNSIGNED)) mx, COUNT(*) n,
               MAX(CAST(corners_home AS UNSIGNED)+CAST(corners_away AS UNSIGNED)) max_cor,
               MAX(CAST(shot_off_home AS UNSIGNED)+CAST(shot_off_away AS UNSIGNED)) max_soff
        FROM tb_data
        GROUP BY home_name, away_name
        """
    )
    for r in cur.fetchall():
        print(dict(r))

with db_cursor() as cur:
    cur.execute(
        """
        SELECT minute, dang_attacks_home, dang_attacks_away, corners_home, corners_away,
               shot_on_home, shot_on_away, shot_off_home, shot_off_away
        FROM match_snapshots WHERE match_id=10 ORDER BY minute
        LIMIT 20
        """
    )
    print("SNAP10")
    for r in cur.fetchall():
        print(dict(r))
