"""Home-IP scraper worker that syncs TotalCorner /match/today into MySQL."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import os
import sys
import time

# Ensure project root is on sys.path
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.config import Config
from app.db import ensure_schema
from app.services.sync import sync_live_matches
from app.timeutil import now as app_now


def _setup_logger() -> logging.Logger:
    log_dir = os.path.join(ROOT, "logs")
    os.makedirs(log_dir, exist_ok=True)
    logger = logging.getLogger("totalcorner_worker")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S")
        fh = RotatingFileHandler(
            os.path.join(log_dir, "totalcorner_worker.log"),
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        fh.setFormatter(fmt)
        logger.addHandler(fh)
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        logger.addHandler(sh)
    return logger


def main() -> None:
    os.environ["DATA_SOURCE"] = "totalcorner"
    Config.DATA_SOURCE = "totalcorner"
    log = _setup_logger()

    # Wait for MySQL / network on boot before entering sync loop
    while True:
        try:
            ensure_schema()
            break
        except Exception as exc:
            log.warning("ensure_schema retry in 10s: %s", exc)
            time.sleep(10)

    interval = max(20, int(Config.SYNC_INTERVAL_SECONDS or 45))
    log.info(
        "TotalCorner worker started (interval=%ss, db=%s/%s)",
        interval,
        Config.MYSQL_HOST,
        Config.MYSQL_DATABASE,
    )

    while True:
        try:
            res = sync_live_matches(force=True)
            log.info(
                "synced live=%s upcoming=%s snapshots=%s alerts=%s",
                res.get("matches", 0),
                res.get("upcoming", 0),
                res.get("snapshots", 0),
                (res.get("alerts") or {}).get("new_hits", 0),
            )
        except Exception as exc:
            log.error("sync error: %s", exc)
        time.sleep(interval)


if __name__ == "__main__":
    main()
