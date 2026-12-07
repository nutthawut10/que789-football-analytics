import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    # Debug off by default — much faster + no traceback page on 0.0.0.0.
    # Set FLASK_DEBUG=1 in .env when developing.
    debug = os.getenv("FLASK_DEBUG", "").lower() in {"1", "true", "yes", "on"}
    app.run(host="0.0.0.0", port=6055, debug=debug, use_reloader=False, threaded=True)
