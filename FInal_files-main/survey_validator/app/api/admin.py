from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from ..audit import record_event
from ..auth.decorators import require_role
from ..extensions import db
from ..models.setting import AppSetting
from ..models.survey import (
    AnomalyException,
    AuditEvent,
    Document,
    Scenario,
    SubmissionTemplate,
    SurveyUpload,
)
from ..models.user import Role, User

bp = Blueprint("admin", __name__)
_ALLOWED_ROLES = {"Analyst", "Reviewer", "Administrator"}
_ALLOWED_RATING_MODES = {"SIMULATED_RATING_ENGINE", "MOCKED_RATING_ENGINE"}


@bp.get("/dashboard")
@require_role("Administrator")
def dashboard():
    role_counts = dict(
        db.session.query(Role.name, func.count(User.id))
        .outerjoin(User, User.role_id == Role.id)
        .group_by(Role.name)
        .all()
    )
    recent_events = (
        AuditEvent.query.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .limit(8)
        .all()
    )
    return jsonify({
        "stats": {
            "total_users": User.query.count(),
            "active_users": User.query.filter_by(is_active=True).count(),
            "analysts": role_counts.get("Analyst", 0),
            "reviewers": role_counts.get("Reviewer", 0),
            "survey_packets": SurveyUpload.query.count(),
            "documents_processed": Document.query.filter_by(status="Extracted").count(),
            "documents_failed": Document.query.filter_by(status="Error").count(),
            "scenarios_identified": Scenario.query.count(),
            "pending_reviews": SubmissionTemplate.query.filter_by(
                status="Ready for Review"
            ).count(),
            "open_exceptions": AnomalyException.query.filter_by(status="Open").count(),
            "blocking_exceptions": AnomalyException.query.filter_by(
                status="Open", is_blocking=True
            ).count(),
        },
        "system": {
            "ai_provider": current_app.config.get("AI_PROVIDER", "deterministic"),
            "rating_mode": current_app.config.get(
                "RATING_ENGINE_MODE", "SIMULATED_RATING_ENGINE"
            ),
            "database": "available",
        },
        "recent_activity": [
            {
                **event.to_dict(),
                "actor": event.actor.username if event.actor else "System",
            }
            for event in recent_events
        ],
    })


@bp.get("/exceptions")
@require_role("Administrator")
def list_exceptions():
    exceptions = (
        AnomalyException.query.order_by(AnomalyException.created_at.desc()).all()
    )
    return jsonify({
        "exceptions": [
            {
                **exception.to_dict(),
                "scenario_code": (
                    exception.scenario.scenario_code if exception.scenario else None
                ),
                "survey_version": (
                    exception.scenario.upload.survey_version
                    if exception.scenario and exception.scenario.upload else None
                ),
            }
            for exception in exceptions
        ]
    })


@bp.get("/audit")
@require_role("Administrator")
def list_audit_events():
    page = request.args.get("page", default=1, type=int)
    per_page = request.args.get("per_page", default=50, type=int)
    if page is None or page < 1 or per_page is None or per_page < 1:
        return jsonify({"error": "page and per_page must be positive integers"}), 400
    per_page = min(per_page, 100)
    query = AuditEvent.query.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
    total = query.count()
    events = query.offset((page - 1) * per_page).limit(per_page).all()
    return jsonify({
        "events": [
            {**event.to_dict(), "actor": event.actor.username if event.actor else "System"}
            for event in events
        ],
        "page": page,
        "per_page": per_page,
        "total": total,
    })


@bp.get("/config")
@require_role("Administrator")
def get_demo_config():
    settings = {item.key: item.value for item in AppSetting.query.all()}
    return jsonify({
        "rating_mode": settings.get(
            "rating_mode", current_app.config.get("RATING_ENGINE_MODE")
        ),
        "movement_threshold": float(settings.get(
            "movement_threshold",
            current_app.config.get("SURVEY_PREMIUM_MOVEMENT_THRESHOLD", 0.15),
        )),
    })


@bp.patch("/config")
@require_role("Administrator")
def update_demo_config():
    payload = request.get_json(silent=True) or {}
    unknown = set(payload) - {"rating_mode", "movement_threshold"}
    if unknown:
        return jsonify({"error": "Unsupported configuration fields"}), 400

    if "rating_mode" in payload:
        rating_mode = payload["rating_mode"]
        if not isinstance(rating_mode, str) or rating_mode not in _ALLOWED_RATING_MODES:
            return jsonify({"error": "Rating mode must be SIMULATED or MOCKED"}), 400
        current_app.config["RATING_ENGINE_MODE"] = rating_mode
        db.session.merge(AppSetting(key="rating_mode", value=rating_mode))
    if "movement_threshold" in payload:
        try:
            threshold = float(payload["movement_threshold"])
        except (TypeError, ValueError):
            return jsonify({"error": "Movement threshold must be a number from 0.05 to 1"}), 400
        if not 0.05 <= threshold <= 1:
            return jsonify({"error": "Movement threshold must be a number from 0.05 to 1"}), 400
        current_app.config["SURVEY_PREMIUM_MOVEMENT_THRESHOLD"] = threshold
        db.session.merge(AppSetting(key="movement_threshold", value=str(threshold)))

    record_event(
        "SystemConfiguration", 1, "demo_configuration_updated", current_user.id,
        "; ".join(f"{key}={value}" for key, value in sorted(payload.items())),
    )
    db.session.commit()
    return get_demo_config()


@bp.get("/users")
@require_role("Administrator")
def list_users():
    users = User.query.order_by(User.username).all()
    return jsonify({"users": [user.to_dict() for user in users]})


@bp.post("/users")
@require_role("Administrator")
def create_user():
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username", "")).strip()
    email = str(payload.get("email", "")).strip().lower()
    password = payload.get("password", "")
    role_name = str(payload.get("role", "")).strip()

    error = _validate_user_fields(username, email, password, role_name, require_password=True)
    if error:
        return jsonify({"error": error}), 400
    if User.query.filter(
        db.or_(func.lower(User.username) == username.lower(), func.lower(User.email) == email)
    ).first():
        return jsonify({"error": "Username or email is already in use"}), 409

    role = Role.query.filter_by(name=role_name).first()
    if role is None:
        return jsonify({"error": "The selected role is not configured"}), 400
    user = User(username=username, email=email, role=role, is_active=True)
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.flush()
        record_event("User", user.id, "user_created", current_user.id, f"role={role_name}")
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Username or email is already in use"}), 409

    return jsonify({"user": user.to_dict()}), 201


@bp.patch("/users/<int:user_id>")
@require_role("Administrator")
def update_user(user_id: int):
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({"error": "User not found"}), 404
    payload = request.get_json(silent=True) or {}

    username = str(payload.get("username", user.username)).strip()
    email = str(payload.get("email", user.email)).strip().lower()
    role_name = str(payload.get("role", user.role.name)).strip()
    is_active = payload.get("is_active", user.is_active)
    password = payload.get("password")

    error = _validate_user_fields(username, email, password, role_name)
    if error:
        return jsonify({"error": error}), 400
    if not isinstance(is_active, bool):
        return jsonify({"error": "is_active must be a boolean"}), 400
    if user.id == current_user.id and not is_active:
        return jsonify({"error": "You cannot deactivate your own account"}), 400
    if (
        user.is_active
        and user.role.name == "Administrator"
        and (not is_active or role_name != "Administrator")
        and User.query.filter(
            User.is_active.is_(True),
            User.role_id == user.role_id,
            User.id != user.id,
        ).count() == 0
    ):
        return jsonify({"error": "At least one active Administrator must remain"}), 409
    duplicate = User.query.filter(
        User.id != user.id,
        db.or_(func.lower(User.username) == username.lower(), func.lower(User.email) == email),
    ).first()
    if duplicate:
        return jsonify({"error": "Username or email is already in use"}), 409

    role = Role.query.filter_by(name=role_name).first()
    if role is None:
        return jsonify({"error": "The selected role is not configured"}), 400
    user.username = username
    user.email = email
    user.role = role
    user.is_active = is_active
    if password:
        user.set_password(password)
    record_event(
        "User", user.id, "user_updated", current_user.id,
        f"role={role_name}; active={is_active}; password_reset={bool(password)}",
    )
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Username or email is already in use"}), 409
    return jsonify({"user": user.to_dict()})


def _validate_user_fields(
    username: str,
    email: str,
    password: object,
    role_name: str,
    *,
    require_password: bool = False,
) -> str | None:
    if not username or len(username) > 80:
        return "Username is required and must be at most 80 characters"
    if not email or len(email) > 120 or "@" not in email:
        return "A valid email address is required"
    if role_name not in _ALLOWED_ROLES:
        return "Role must be Analyst, Reviewer, or Administrator"
    if (require_password or password) and (
        not isinstance(password, str) or len(password) < 10
    ):
        return "Password must be at least 10 characters"
    return None
