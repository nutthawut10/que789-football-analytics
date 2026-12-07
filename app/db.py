from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

from app.config import Config


def get_connection():
    conn = pymysql.connect(
        host=Config.MYSQL_HOST,
        port=Config.MYSQL_PORT,
        user=Config.MYSQL_USER,
        password=Config.MYSQL_PASSWORD,
        database=Config.MYSQL_DATABASE,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=15,
        read_timeout=30,
        write_timeout=30,
    )
    # Keep MySQL session clock aligned with app timezone (Asia/Bangkok)
    try:
        with conn.cursor() as cur:
            cur.execute("SET time_zone = %s", (Config.APP_TIMEZONE_OFFSET,))
        conn.commit()
    except Exception:
        pass
    return conn


@contextmanager
def db_cursor(commit: bool = False):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            yield cur
            if commit:
                conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def execute_script(sql_text: str):
    statements = [s.strip() for s in sql_text.split(";") if s.strip()]
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for stmt in statements:
                cur.execute(stmt)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_schema():
    """Apply lightweight migrations for history/archive columns."""
    # Feature tables first so later ALTERs on them succeed on fresh DBs
    try:
        from app.services.conditions import ensure_condition_tables

        ensure_condition_tables()
    except Exception:
        pass
    try:
        from app.services.watchlist import ensure_watchlist_table

        ensure_watchlist_table()
    except Exception:
        pass

    alters = [
        "ALTER TABLE matches ADD COLUMN finished_at DATETIME NULL",
        "ALTER TABLE matches ADD COLUMN archive_note VARCHAR(80) NULL",
        "ALTER TABLE matches ADD COLUMN chart_source VARCHAR(40) NULL",
        "CREATE INDEX idx_matches_finished ON matches (finished_at)",
        "CREATE INDEX idx_matches_status_finished ON matches (status, finished_at)",
        """
        UPDATE matches
        SET finished_at = COALESCE(finished_at, last_synced_at, updated_at, NOW())
        WHERE status IN ('FT','AET','PEN') AND finished_at IS NULL AND is_demo=0
        """,
        "ALTER TABLE notify_settings ADD COLUMN quiet_start TIME NULL",
        "ALTER TABLE notify_settings ADD COLUMN quiet_end TIME NULL",
        "ALTER TABLE notify_settings ADD COLUMN global_cooldown_minutes INT NOT NULL DEFAULT 5",
        "ALTER TABLE notify_settings ADD COLUMN telegram_bot_token VARCHAR(255) NULL",
        "ALTER TABLE notify_settings ADD COLUMN telegram_chat_id VARCHAR(64) NULL",
        "ALTER TABLE notify_settings ADD COLUMN telegram_enabled TINYINT(1) NOT NULL DEFAULT 0",
        # Hot-path indexes (live board filter + alert cooldown lookups)
        "CREATE INDEX idx_matches_status ON matches (status)",
        "CREATE INDEX idx_hits_match_side ON alert_hits (match_id, side, created_at)",
        "CREATE INDEX idx_snapshots_match_minute ON match_snapshots (match_id, minute)",
        # Legacy feed dedupe probe runs once per live match per sync
        "CREATE INDEX idx_tbdata_dedupe ON tb_data (home_name, away_name, date, time_inplay)",
    ]
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for sql in alters:
                try:
                    cur.execute(sql)
                except Exception:
                    # Idempotent migrations — duplicates/missing tables are fine
                    pass
        conn.commit()
    finally:
        conn.close()
