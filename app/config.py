import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret")
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "db_soccer")

    API_FOOTBALL_KEY = os.getenv("API_FOOTBALL_KEY", "").strip()
    API_FOOTBALL_BASE = os.getenv(
        "API_FOOTBALL_BASE", "https://v3.football.api-sports.io"
    ).rstrip("/")

    # totalcorner | db-only | fotmob | api-football | demo
    DATA_SOURCE = os.getenv("DATA_SOURCE", "totalcorner").strip().lower()
    DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() in {"1", "true", "yes", "on"}
    ALLOW_DEMO_FALLBACK = os.getenv("ALLOW_DEMO_FALLBACK", "false").lower() in {
        "1", "true", "yes", "on"
    }

    # free (100/day) | pro (~7500/day) — presets only fill unset knobs below
    API_PLAN = os.getenv("API_PLAN", "pro").strip().lower()

    # Budget-aware realtime defaults (Pro-safe ~5–6k req/day with live board open).
    # Free plan: set API_PLAN=free or override each knob in .env.
    SYNC_INTERVAL_SECONDS = int(os.getenv("SYNC_INTERVAL_SECONDS", "60"))
    UI_REFRESH_SECONDS = int(os.getenv("UI_REFRESH_SECONDS", "15"))
    API_STATS_GAP_SECONDS = float(os.getenv("API_STATS_GAP_SECONDS", "2.0"))
    API_STATS_PER_SYNC = int(os.getenv("API_STATS_PER_SYNC", "4"))
    API_ARCHIVE_PER_SYNC = int(os.getenv("API_ARCHIVE_PER_SYNC", "2"))
    # Soft daily cap; 0 = unlimited. Reserve kept for archive / Sync Now.
    API_DAILY_BUDGET = int(os.getenv("API_DAILY_BUDGET", "6500"))
    API_BUDGET_RESERVE = int(os.getenv("API_BUDGET_RESERVE", "400"))

    # Odds (API-Football /odds + /odds/live)
    ODDS_ENABLED = os.getenv("ODDS_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
    # Preferred bookmakers (pre-match): Bet365, William Hill, Pinnacle, Unibet, 10Bet
    ODDS_BOOKMAKER_IDS = os.getenv("ODDS_BOOKMAKER_IDS", "8,7,4,16,1")
    ODDS_LIVE_CACHE_SECONDS = int(os.getenv("ODDS_LIVE_CACHE_SECONDS", "90"))
    ODDS_PREMATCH_CACHE_SECONDS = int(os.getenv("ODDS_PREMATCH_CACHE_SECONDS", "900"))
    ODDS_PREMATCH_MAX_PAGES = int(os.getenv("ODDS_PREMATCH_MAX_PAGES", "2"))

    @classmethod
    def _apply_plan_presets(cls) -> None:
        """Apply Free/Pro presets when env left the aggressive Pro-old defaults unset.

        Called once at import. Explicit .env values always win (already loaded above).
        This only rewrites knobs when API_PLAN=free and user did not set them.
        """
        if cls.API_PLAN not in {"free", "pro"}:
            return
        # Detect "user did not override" via raw env presence, not current values.
        env = os.environ
        if cls.API_PLAN == "free":
            presets = {
                "SYNC_INTERVAL_SECONDS": 600,
                "UI_REFRESH_SECONDS": 30,
                "API_STATS_GAP_SECONDS": 7.0,
                "API_STATS_PER_SYNC": 1,
                "API_ARCHIVE_PER_SYNC": 1,
                "API_DAILY_BUDGET": 90,
                "API_BUDGET_RESERVE": 10,
                "ODDS_ENABLED": False,
                "ODDS_LIVE_CACHE_SECONDS": 300,
                "ODDS_PREMATCH_CACHE_SECONDS": 3600,
                "ODDS_PREMATCH_MAX_PAGES": 1,
            }
            if "SYNC_INTERVAL_SECONDS" not in env:
                cls.SYNC_INTERVAL_SECONDS = presets["SYNC_INTERVAL_SECONDS"]
            if "UI_REFRESH_SECONDS" not in env:
                cls.UI_REFRESH_SECONDS = presets["UI_REFRESH_SECONDS"]
            if "API_STATS_GAP_SECONDS" not in env:
                cls.API_STATS_GAP_SECONDS = presets["API_STATS_GAP_SECONDS"]
            if "API_STATS_PER_SYNC" not in env:
                cls.API_STATS_PER_SYNC = presets["API_STATS_PER_SYNC"]
            if "API_ARCHIVE_PER_SYNC" not in env:
                cls.API_ARCHIVE_PER_SYNC = presets["API_ARCHIVE_PER_SYNC"]
            if "API_DAILY_BUDGET" not in env:
                cls.API_DAILY_BUDGET = presets["API_DAILY_BUDGET"]
            if "API_BUDGET_RESERVE" not in env:
                cls.API_BUDGET_RESERVE = presets["API_BUDGET_RESERVE"]
            if "ODDS_ENABLED" not in env:
                cls.ODDS_ENABLED = presets["ODDS_ENABLED"]
            if "ODDS_LIVE_CACHE_SECONDS" not in env:
                cls.ODDS_LIVE_CACHE_SECONDS = presets["ODDS_LIVE_CACHE_SECONDS"]
            if "ODDS_PREMATCH_CACHE_SECONDS" not in env:
                cls.ODDS_PREMATCH_CACHE_SECONDS = presets["ODDS_PREMATCH_CACHE_SECONDS"]
            if "ODDS_PREMATCH_MAX_PAGES" not in env:
                cls.ODDS_PREMATCH_MAX_PAGES = presets["ODDS_PREMATCH_MAX_PAGES"]

    # Optional Telegram Bot alerts (preferred). LINE Notify is retired.
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    # Legacy env (ignored for sending; kept so old .env files do not break import)
    LINE_NOTIFY_TOKEN = os.getenv("LINE_NOTIFY_TOKEN", "").strip()

    @classmethod
    def odds_bookmaker_ids(cls) -> list[int]:
        ids: list[int] = []
        for part in (cls.ODDS_BOOKMAKER_IDS or "").split(","):
            part = part.strip()
            if not part:
                continue
            try:
                ids.append(int(part))
            except ValueError:
                continue
        return ids or [8, 7, 4]

    # Display / DB session timezone (Thailand)
    APP_TIMEZONE = os.getenv("APP_TIMEZONE", "Asia/Bangkok").strip() or "Asia/Bangkok"
    APP_TIMEZONE_OFFSET = os.getenv("APP_TIMEZONE_OFFSET", "+07:00").strip() or "+07:00"

    @classmethod
    def data_source(cls) -> str:
        if cls.DEMO_MODE or cls.DATA_SOURCE == "demo":
            return "demo"
        if cls.DATA_SOURCE in {"totalcorner", "db-only"}:
            return cls.DATA_SOURCE
        if cls.DATA_SOURCE == "api-football" and cls.API_FOOTBALL_KEY:
            return "api-football"
        if cls.DATA_SOURCE == "api-football" and not cls.API_FOOTBALL_KEY:
            return "fotmob"
        return "fotmob"

    @classmethod
    def use_live_api(cls) -> bool:
        return cls.data_source() != "demo"


Config._apply_plan_presets()
