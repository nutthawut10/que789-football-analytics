"""Generate realistic Soccer789-style demo matches with minute snapshots."""

from __future__ import annotations

import random
from datetime import timedelta

from app.db import db_cursor
from app.timeutil import now_naive


DEMO_MATCHES = [
    {
        "league": ("Premier League", "England"),
        "home": "Arsenal",
        "away": "Chelsea",
        "pattern": "home_pressure",
        "elapsed": 38,
        "goals": (1, 0),
    },
    {
        "league": ("La Liga", "Spain"),
        "home": "Sevilla",
        "away": "Valencia",
        "pattern": "away_pressure",
        "elapsed": 64,
        "goals": (0, 2),
    },
    {
        "league": ("Serie A", "Italy"),
        "home": "Inter",
        "away": "Napoli",
        "pattern": "oscillating",
        "elapsed": 52,
        "goals": (1, 1),
    },
    {
        "league": ("Bundesliga", "Germany"),
        "home": "Dortmund",
        "away": "Leipzig",
        "pattern": "home_wasteful",
        "elapsed": 71,
        "goals": (0, 0),
    },
    {
        "league": ("Ligue 1", "France"),
        "home": "Lyon",
        "away": "Nice",
        "pattern": "balanced",
        "elapsed": 27,
        "goals": (0, 0),
    },
]


def _upsert_league(cur, name: str, country: str) -> int:
    cur.execute("SELECT id FROM leagues WHERE name=%s", (name,))
    row = cur.fetchone()
    if row:
        return row["id"]
    cur.execute(
        "INSERT INTO leagues (api_id, name, country) VALUES (%s, %s, %s)",
        (None, name, country),
    )
    return cur.lastrowid


def _upsert_team(cur, name: str) -> int:
    cur.execute("SELECT id FROM teams WHERE name=%s", (name,))
    row = cur.fetchone()
    if row:
        return row["id"]
    cur.execute(
        "INSERT INTO teams (api_id, name, short_name) VALUES (%s, %s, %s)",
        (None, name, name[:12]),
    )
    return cur.lastrowid


def _gen_series(pattern: str, elapsed: int, goals: tuple[int, int]) -> list[dict]:
    rng = random.Random(hash(pattern) % 10_000)
    home_g, away_g = goals
    h_att = a_att = 0
    h_dang = a_dang = 0
    h_on = a_on = 0
    h_off = a_off = 0
    h_cor = a_cor = 0
    h_yel = a_yel = 0
    h_red = a_red = 0
    snapshots = []
    scored_home = 0
    scored_away = 0

    for minute in range(0, elapsed + 1):
        # Pattern weights for dangerous attacks increments
        if pattern == "home_pressure":
            dh, da = (1 if rng.random() < 0.55 else 0), (1 if rng.random() < 0.22 else 0)
            sh_on = 1 if rng.random() < 0.12 else 0
            sa_on = 1 if rng.random() < 0.04 else 0
        elif pattern == "away_pressure":
            dh, da = (1 if rng.random() < 0.22 else 0), (1 if rng.random() < 0.58 else 0)
            sh_on = 1 if rng.random() < 0.04 else 0
            sa_on = 1 if rng.random() < 0.13 else 0
        elif pattern == "home_wasteful":
            dh, da = (1 if rng.random() < 0.62 else 0), (1 if rng.random() < 0.20 else 0)
            sh_on = 1 if rng.random() < 0.03 else 0
            sa_on = 1 if rng.random() < 0.05 else 0
        elif pattern == "oscillating":
            phase = (minute // 8) % 2
            if phase == 0:
                dh, da = (1 if rng.random() < 0.50 else 0), (1 if rng.random() < 0.25 else 0)
            else:
                dh, da = (1 if rng.random() < 0.25 else 0), (1 if rng.random() < 0.50 else 0)
            sh_on = 1 if rng.random() < 0.08 else 0
            sa_on = 1 if rng.random() < 0.08 else 0
        else:  # balanced
            dh, da = (1 if rng.random() < 0.35 else 0), (1 if rng.random() < 0.35 else 0)
            sh_on = 1 if rng.random() < 0.06 else 0
            sa_on = 1 if rng.random() < 0.06 else 0

        sh_off = 1 if rng.random() < 0.08 else 0
        sa_off = 1 if rng.random() < 0.07 else 0
        h_att += dh + (1 if rng.random() < 0.25 else 0)
        a_att += da + (1 if rng.random() < 0.25 else 0)
        h_dang += dh
        a_dang += da
        h_on += sh_on
        a_on += sa_on
        h_off += sh_off
        a_off += sa_off
        if rng.random() < 0.06:
            h_cor += 1
        if rng.random() < 0.05:
            a_cor += 1
        if rng.random() < 0.01:
            h_yel += 1
        if rng.random() < 0.01:
            a_yel += 1

        # Assign goals near end of match timeline
        gh = home_g if minute >= max(12, elapsed - 3) else min(scored_home, home_g)
        ga = away_g if minute >= max(12, elapsed - 3) else min(scored_away, away_g)
        if minute > 0 and scored_home < home_g and rng.random() < 0.04:
            scored_home += 1
        if minute > 0 and scored_away < away_g and rng.random() < 0.04:
            scored_away += 1
        gh, ga = scored_home, scored_away
        if minute == elapsed:
            gh, ga = home_g, away_g

        total_poss_bias = (h_dang - a_dang)
        poss_home = max(35, min(65, 50 + total_poss_bias))
        snapshots.append(
            {
                "minute": minute,
                "home_goals": gh,
                "away_goals": ga,
                "attacks_home": h_att,
                "attacks_away": a_att,
                "dang_attacks_home": h_dang,
                "dang_attacks_away": a_dang,
                "shot_on_home": h_on,
                "shot_on_away": a_on,
                "shot_off_home": h_off,
                "shot_off_away": a_off,
                "corners_home": h_cor,
                "corners_away": a_cor,
                "possession_home": poss_home,
                "possession_away": 100 - poss_home,
                "yellow_home": h_yel,
                "yellow_away": a_yel,
                "red_home": h_red,
                "red_away": a_red,
            }
        )
    return snapshots


def seed_demo_matches(force: bool = False) -> int:
    """Create/replace demo live matches. Returns number of matches seeded."""
    with db_cursor(commit=True) as cur:
        cur.execute("SELECT COUNT(*) AS c FROM matches WHERE is_demo=1 AND status='LIVE'")
        existing = cur.fetchone()["c"]
        if existing and not force:
            # Advance demo clocks a bit so charts feel alive on refresh
            _tick_demo_matches(cur)
            return existing

        if force:
            cur.execute("DELETE FROM match_events WHERE match_id IN (SELECT id FROM matches WHERE is_demo=1)")
            cur.execute("DELETE FROM match_snapshots WHERE match_id IN (SELECT id FROM matches WHERE is_demo=1)")
            cur.execute("DELETE FROM matches WHERE is_demo=1")

        created = 0
        for item in DEMO_MATCHES:
            league_id = _upsert_league(cur, item["league"][0], item["league"][1])
            home_id = _upsert_team(cur, item["home"])
            away_id = _upsert_team(cur, item["away"])
            kickoff = now_naive() - timedelta(minutes=item["elapsed"] + 5)
            cur.execute(
                """
                INSERT INTO matches
                (api_fixture_id, league_id, home_team_id, away_team_id, status, elapsed,
                 home_goals, away_goals, kickoff_at, is_demo, last_synced_at)
                VALUES (%s,%s,%s,%s,'LIVE',%s,%s,%s,%s,1,NOW())
                """,
                (
                    None,
                    league_id,
                    home_id,
                    away_id,
                    item["elapsed"],
                    item["goals"][0],
                    item["goals"][1],
                    kickoff,
                ),
            )
            match_id = cur.lastrowid
            snaps = _gen_series(item["pattern"], item["elapsed"], item["goals"])
            for s in snaps:
                cur.execute(
                    """
                    INSERT INTO match_snapshots
                    (match_id, minute, home_goals, away_goals, attacks_home, attacks_away,
                     dang_attacks_home, dang_attacks_away, shot_on_home, shot_on_away,
                     shot_off_home, shot_off_away, corners_home, corners_away,
                     possession_home, possession_away, yellow_home, yellow_away, red_home, red_away)
                    VALUES
                    (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        match_id,
                        s["minute"],
                        s["home_goals"],
                        s["away_goals"],
                        s["attacks_home"],
                        s["attacks_away"],
                        s["dang_attacks_home"],
                        s["dang_attacks_away"],
                        s["shot_on_home"],
                        s["shot_on_away"],
                        s["shot_off_home"],
                        s["shot_off_away"],
                        s["corners_home"],
                        s["corners_away"],
                        s["possession_home"],
                        s["possession_away"],
                        s["yellow_home"],
                        s["yellow_away"],
                        s["red_home"],
                        s["red_away"],
                    ),
                )
            # Goal events
            if item["goals"][0]:
                cur.execute(
                    """
                    INSERT INTO match_events (match_id, minute, team_side, event_type, detail, player_name)
                    VALUES (%s,%s,'home','Goal','Normal Goal','Demo Player')
                    """,
                    (match_id, max(10, item["elapsed"] // 3)),
                )
            if item["goals"][1]:
                cur.execute(
                    """
                    INSERT INTO match_events (match_id, minute, team_side, event_type, detail, player_name)
                    VALUES (%s,%s,'away','Goal','Normal Goal','Demo Player')
                    """,
                    (match_id, max(15, item["elapsed"] // 2)),
                )
            created += 1
        return created


def _tick_demo_matches(cur):
    """Advance each demo match by 1 minute with incremental stats."""
    cur.execute(
        """
        SELECT id, elapsed, home_goals, away_goals
        FROM matches
        WHERE is_demo=1 AND status='LIVE'
        """
    )
    matches = cur.fetchall()
    for m in matches:
        minute = min(90, m["elapsed"] + 1)
        cur.execute(
            """
            SELECT * FROM match_snapshots
            WHERE match_id=%s
            ORDER BY minute DESC LIMIT 1
            """,
            (m["id"],),
        )
        last = cur.fetchone()
        if not last:
            continue
        if last["minute"] >= minute:
            cur.execute(
                "UPDATE matches SET elapsed=%s, last_synced_at=NOW() WHERE id=%s",
                (minute, m["id"]),
            )
            continue

        inc_h = 1 if random.random() < 0.45 else 0
        inc_a = 1 if random.random() < 0.35 else 0
        row = {
            "minute": minute,
            "home_goals": last["home_goals"],
            "away_goals": last["away_goals"],
            "attacks_home": last["attacks_home"] + inc_h + (1 if random.random() < 0.3 else 0),
            "attacks_away": last["attacks_away"] + inc_a + (1 if random.random() < 0.3 else 0),
            "dang_attacks_home": last["dang_attacks_home"] + inc_h,
            "dang_attacks_away": last["dang_attacks_away"] + inc_a,
            "shot_on_home": last["shot_on_home"] + (1 if random.random() < 0.08 else 0),
            "shot_on_away": last["shot_on_away"] + (1 if random.random() < 0.07 else 0),
            "shot_off_home": last["shot_off_home"] + (1 if random.random() < 0.08 else 0),
            "shot_off_away": last["shot_off_away"] + (1 if random.random() < 0.07 else 0),
            "corners_home": last["corners_home"] + (1 if random.random() < 0.05 else 0),
            "corners_away": last["corners_away"] + (1 if random.random() < 0.05 else 0),
            "possession_home": last["possession_home"],
            "possession_away": last["possession_away"],
            "yellow_home": last["yellow_home"],
            "yellow_away": last["yellow_away"],
            "red_home": last["red_home"],
            "red_away": last["red_away"],
        }
        bias = row["dang_attacks_home"] - row["dang_attacks_away"]
        row["possession_home"] = max(35, min(65, 50 + bias))
        row["possession_away"] = 100 - row["possession_home"]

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
              possession_home=VALUES(possession_home), possession_away=VALUES(possession_away)
            """,
            (
                m["id"],
                row["minute"],
                row["home_goals"],
                row["away_goals"],
                row["attacks_home"],
                row["attacks_away"],
                row["dang_attacks_home"],
                row["dang_attacks_away"],
                row["shot_on_home"],
                row["shot_on_away"],
                row["shot_off_home"],
                row["shot_off_away"],
                row["corners_home"],
                row["corners_away"],
                row["possession_home"],
                row["possession_away"],
                row["yellow_home"],
                row["yellow_away"],
                row["red_home"],
                row["red_away"],
            ),
        )
        status = "FT" if minute >= 90 else "LIVE"
        cur.execute(
            """
            UPDATE matches
            SET elapsed=%s, status=%s, home_goals=%s, away_goals=%s, last_synced_at=NOW()
            WHERE id=%s
            """,
            (minute, status, row["home_goals"], row["away_goals"], m["id"]),
        )
