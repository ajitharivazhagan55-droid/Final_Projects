from flask import Blueprint, current_app, jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db

bp = Blueprint("health", __name__)


@bp.get("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        current_app.logger.exception("Health check could not reach the database")
        return jsonify({
            "status": "unavailable",
            "database": "unavailable",
            "ai_provider": current_app.config.get("AI_PROVIDER", "deterministic"),
            "ai_fallback_reason": current_app.config.get("AI_FALLBACK_REASON"),
        }), 503

    return jsonify({
        "status": "ok",
        "database": "available",
        "ai_provider": current_app.config.get("AI_PROVIDER", "deterministic"),
        "ai_fallback_reason": current_app.config.get("AI_FALLBACK_REASON"),
        "rating_engine_mode": current_app.config.get(
            "RATING_ENGINE_MODE", "SIMULATED_RATING_ENGINE"
        ),
    })
