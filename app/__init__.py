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

    app.register_blueprint(views_bp)
    app.register_blueprint(api_bp)

    @app.before_request
    def _bind_locale():
        # Prefer explicit cookie; allow ?lang=en|th once then cookie is set by client
        raw = request.cookies.get(COOKIE_NAME) or request.args.get("lang") or DEFAULT_LANG
        set_locale(normalize_lang(raw))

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

    if not scheduler.running:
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
        try:
            from app.services.sync import ensure_seeded

            ensure_seeded()
        except Exception as exc:
            app.logger.warning("Initial seed failed: %s", exc)

    return app
