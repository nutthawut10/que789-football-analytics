from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, request

from app.config import Config
from app.i18n import COOKIE_NAME, DEFAULT_LANG, get_locale, inject_i18n, normalize_lang, set_locale
from app.routes.api import api_bp
from app.routes.views import views_bp


scheduler = BackgroundScheduler(daemon=True)


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    # Always reload templates/static metadata in this local app so brand/UI
    # edits show up without needing debug mode / full process recycle.
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.jinja_env.auto_reload = True
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 86400
    app.json.sort_keys = False

    app.register_blueprint(views_bp)
    app.register_blueprint(api_bp)

    @app.before_request
    def _bind_locale():
        # Prefer explicit ?lang=en|th, then cookie, then Accept-Language header
        q_lang = request.args.get("lang")
        raw = q_lang or request.cookies.get(COOKIE_NAME) or (
            request.accept_languages.best_match(["th", "en"]) if request.accept_languages else None
        ) or DEFAULT_LANG
        set_locale(normalize_lang(raw))

    @app.after_request
    def _persist_locale_cookie(response):
        q_lang = request.args.get("lang")
        if q_lang and q_lang.strip().lower() in {"en", "th"}:
            response.set_cookie(COOKIE_NAME, normalize_lang(q_lang), max_age=60 * 60 * 24 * 365, samesite="Lax")
        return response

    @app.context_processor
    def inject_globals():
        return {
            "app_mode": Config.data_source(),
            "sync_interval": Config.SYNC_INTERVAL_SECONDS,
            "ui_refresh": Config.UI_REFRESH_SECONDS,
            "app_timezone": Config.APP_TIMEZONE,
            **inject_i18n(),
        }

    # Align APScheduler / process wall-clock with app timezone when possible
    try:
        import os
        import time

        os.environ.setdefault("TZ", Config.APP_TIMEZONE)
        if hasattr(time, "tzset"):
            time.tzset()
    except Exception:
        pass

    def _scheduled_sync():
        with app.app_context():
            try:
                from app.services.sync import sync_live_matches

                sync_live_matches()
            except Exception as exc:
                app.logger.warning("Scheduled sync failed: %s", exc)

    def _warm_live_board():
        with app.app_context():
            try:
                from app.routes.api import warm_live_board, warm_recent_matches

                warm_live_board()
                warm_recent_matches()
            except Exception as exc:
                app.logger.warning("Live board warm failed: %s", exc)

    from datetime import datetime

    # Refresh the shared board cache before the 12s poll asks for it.
    # db-only still needs this: the page does not sync, it only reads MySQL.
    if not scheduler.running:
        scheduler.add_job(
            _warm_live_board,
            "interval",
            seconds=10,
            id="live_board_warm",
            replace_existing=True,
            max_instances=1,
            next_run_time=datetime.now(),
        )
        if Config.data_source() != "db-only":
            scheduler.add_job(
                _scheduled_sync,
                "interval",
                seconds=max(15, Config.SYNC_INTERVAL_SECONDS),
                id="live_sync",
                replace_existing=True,
                max_instances=1,
            )
        scheduler.start()

    # Initial schema + seed/sync
    with app.app_context():
        try:
            from app.db import ensure_schema

            ensure_schema()
        except Exception as exc:
            app.logger.warning("Schema ensure failed: %s", exc)
        if Config.data_source() != "db-only":
            try:
                from app.services.sync import ensure_seeded

                ensure_seeded()
            except Exception as exc:
                app.logger.warning("Initial seed failed: %s", exc)

    return app
