"""Flask entry point for the Steam library and play-cost analysis system."""

from flask import Flask, jsonify

from config import Config, resolve_secret_key
from database.db import DatabaseConfigError

DB_NOT_CONFIGURED_MESSAGE = (
    "Database is not configured for this deployment. Set DB_NAME, DB_USER "
    "and DB_PASSWORD in .env as described in README section 2."
)


def create_app() -> Flask:
    app = Flask(__name__)
    app.secret_key = resolve_secret_key()
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    @app.errorhandler(DatabaseConfigError)
    def _handle_database_config_error(_exc: DatabaseConfigError):
        # The message is deliberately static: the exception text names the
        # variable but the response never echoes configured values.
        return jsonify(
            {"error": DB_NOT_CONFIGURED_MESSAGE, "error_code": "db_not_configured"}
        ), 503

    from routes.auth import bp as auth_bp
    from routes.games import bp as games_bp
    from routes.games import register_error_handlers
    from routes.pages import page_bp
    from routes.purchases import bp as purchases_bp
    from routes.purchases import register_error_handlers as register_purchase_handlers
    from routes.statistics import bp as stats_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(games_bp)
    app.register_blueprint(purchases_bp)
    app.register_blueprint(stats_bp)
    app.register_blueprint(page_bp)
    register_error_handlers(app)
    register_purchase_handlers(app)

    @app.context_processor
    def inject_steam_user():
        # Only public profile fields reach templates; never the API key.
        from flask import session

        user = session.get("steam_user")
        public = None
        if user:
            public = {
                "persona_name": user.get("persona_name"),
                "avatar_url": user.get("avatar_url"),
                "profile_url": user.get("profile_url"),
            }
        return {"steam_user": public}

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "phase": "S10"})

    return app


app = create_app()

if __name__ == "__main__":
    # Bind to loopback only; this app is for local use.
    app.run(
        host=Config.FLASK_HOST,
        port=Config.FLASK_PORT,
        debug=Config.FLASK_DEBUG,
    )
