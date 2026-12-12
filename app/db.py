from contextlib import contextmanager
import queue
import threading
import time

import pymysql
from pymysql.cursors import DictCursor

from app.config import Config

_POOL_MAX = 8
_pool: queue.LifoQueue = queue.LifoQueue(maxsize=_POOL_MAX)
_pool_lock = threading.Lock()


def _create_raw_connection():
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
    try:
        with conn.cursor() as cur:
            cur.execute("SET time_zone = %s", (Config.APP_TIMEZONE_OFFSET,))
        conn.commit()
    except Exception:
        pass
    return conn


class _PooledConnection:
    """Thin proxy so conn.close() returns healthy connections to the pool."""

    def __init__(self, raw):
        self._raw = raw
        self._returned = False

    def __getattr__(self, name):
        return getattr(self._raw, name)

    def close(self):
        if self._returned or self._raw is None:
            return
        self._returned = True
        raw = self._raw
        self._raw = None
        try:
            if raw.open:
                try:
                    raw.rollback()
                except Exception:
                    pass
                raw._que_used = time.monotonic()
                _pool.put_nowait(raw)
                return
        except queue.Full:
            pass
        except Exception:
            pass
        try:
            raw.close()
        except Exception:
            pass


def get_connection():
    while True:
        try:
            raw = _pool.get_nowait()
        except queue.Empty:
            return _PooledConnection(_create_raw_connection())
        # Remote MySQL: a ping on every checkout costs a full round trip.
        # A connection used in the last few seconds is still the one we just returned.
        if time.monotonic() - getattr(raw, "_que_used", 0) < 20:
            return _PooledConnection(raw)
        try:
            raw.ping(reconnect=True)
            return _PooledConnection(raw)
        except Exception:
            try:
                raw.close()
            except Exception:
                pass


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
    """Apply lightweight migrations for history/archive columns (fast skip if already applied)."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS n
                FROM information_schema.TABLES
                WHERE TABLE_SCHEMA=%s AND TABLE_NAME='scrape_cache'
                """,
                (Config.MYSQL_DATABASE,),
            )
            if int((cur.fetchone() or {}).get("n") or 0) > 0:
                return
    except Exception:
        pass
    finally:
        conn.close()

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
        """
        CREATE TABLE IF NOT EXISTS scrape_cache (
            cache_key VARCHAR(64) PRIMARY KEY,
            payload_json LONGTEXT NOT NULL,
            updated_at DATETIME NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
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


def set_scrape_cache(cache_key: str, payload) -> None:
    """Persist JSON payload into MySQL scrape_cache for shared reader/writer access."""
    import json

    raw = json.dumps(payload, ensure_ascii=False, default=str)
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO scrape_cache (cache_key, payload_json, updated_at)
            VALUES (%s, %s, NOW())
            ON DUPLICATE KEY UPDATE
              payload_json = VALUES(payload_json),
              updated_at = NOW()
            """,
            (cache_key, raw),
        )


def get_scrape_cache(cache_key: str):
    """Read JSON payload + updated_at from MySQL scrape_cache."""
    import json

    with db_cursor() as cur:
        cur.execute(
            "SELECT payload_json, updated_at FROM scrape_cache WHERE cache_key=%s",
            (cache_key,),
        )
        row = cur.fetchone()
    if not row:
        return None, None
    try:
        return json.loads(row["payload_json"]), row.get("updated_at")
    except Exception:
        return None, row.get("updated_at")
