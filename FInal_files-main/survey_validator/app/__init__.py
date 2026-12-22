import httpx
from flask import Flask
from flask_login import LoginManager
from sqlalchemy.exc import OperationalError

from .config import Config
from .extensions import db

login_manager = LoginManager()


def _configure_ai_provider(app: Flask) -> None:
    if app.testing or app.config.get("AI_PROVIDER") != "ollama":
        return
    try:
        response = httpx.get(
            f"{app.config['OLLAMA_BASE_URL'].rstrip('/')}/api/tags",
            timeout=2.0,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
            raise ValueError("Ollama returned an invalid model list")
        if any(not isinstance(model, dict) for model in payload["models"]):
            raise ValueError("Ollama returned an invalid model list")
        available_models = {model.get("name") for model in payload["models"]}
        if app.config["OLLAMA_MODEL"] not in available_models:
            raise ValueError("configured model is not installed")
    except (httpx.HTTPError, ValueError):
        app.logger.warning(
            "Configured Ollama model is unavailable; using deterministic extraction"
        )
        app.config["AI_PROVIDER"] = "deterministic"
        app.config["AI_FALLBACK_REASON"] = "Ollama or the configured model is unavailable"


def create_app(config: Config | None = None):
    app = Flask(__name__, instance_relative_config=False)
    cfg = config or Config()
    app.config.from_object(cfg)
    _configure_ai_provider(app)

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"

    from .models.user import User

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    from .api.admin import bp as admin_bp
    from .api.audit import bp as audit_bp
    from .api.auth_api import bp as auth_bp
    from .api.health import bp as health_bp
    from .api.historical import bp as historical_bp
    from .api.mappings import bp as mappings_bp
    from .api.reviews import bp as reviews_bp
    from .api.scenarios import bp as scenarios_bp
    from .api.submissions import bp as submissions_bp
    from .api.templates_api import bp as templates_bp
    from .api.uploads import bp as uploads_bp

    app.register_blueprint(uploads_bp, url_prefix="/api/uploads")
    app.register_blueprint(scenarios_bp, url_prefix="/api/scenarios")
    app.register_blueprint(mappings_bp, url_prefix="/api/mappings")
    app.register_blueprint(historical_bp, url_prefix="/api/historical")
    app.register_blueprint(templates_bp, url_prefix="/api/templates")
    app.register_blueprint(audit_bp, url_prefix="/api/audit")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(health_bp, url_prefix="/api")
    app.register_blueprint(admin_bp, url_prefix="/api/admin")
    app.register_blueprint(reviews_bp, url_prefix="/api/reviews")
    app.register_blueprint(submissions_bp, url_prefix="/api/submissions")

    from .models.setting import AppSetting

    with app.app_context():
        try:
            saved_settings = {
                item.key: item.value for item in AppSetting.query.all()
            }
        except OperationalError:
            app.logger.info("Saved demo configuration is not available before database setup")
        else:
            rating_mode = saved_settings.get("rating_mode")
            if rating_mode in {"SIMULATED_RATING_ENGINE", "MOCKED_RATING_ENGINE"}:
                app.config["RATING_ENGINE_MODE"] = rating_mode
            movement_threshold = saved_settings.get("movement_threshold")
            if movement_threshold is not None:
                try:
                    threshold = float(movement_threshold)
                except ValueError:
                    app.logger.warning("Ignoring invalid saved premium movement threshold")
                else:
                    if 0.05 <= threshold <= 1:
                        app.config["SURVEY_PREMIUM_MOVEMENT_THRESHOLD"] = threshold

    return app
