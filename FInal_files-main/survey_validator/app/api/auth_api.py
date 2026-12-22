from flask import Blueprint, jsonify, request, session
from flask_login import current_user, login_user, logout_user

from ..models.user import User

bp = Blueprint("auth", __name__)


@bp.post("/login")
def login():
    payload = request.get_json(silent=True) or {}
    identifier = str(payload.get("username") or payload.get("email") or "").strip()
    password = payload.get("password", "")
    if not identifier or not password:
        return jsonify({"error": "username or email and password are required"}), 400

    user = User.query.filter(
        (User.username.ilike(identifier)) | (User.email.ilike(identifier))
    ).first()
    if user is None or not user.is_active or not user.check_password(password):
        return jsonify({"error": "Invalid username or password"}), 401

    login_user(user, remember=False)
    session.permanent = True
    return jsonify({"user": user.to_dict()})


@bp.post("/logout")
def logout():
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication required"}), 401
    logout_user()
    return jsonify({"status": "logged_out"})


@bp.get("/me")
def me():
    if not current_user.is_authenticated or not current_user.is_active:
        return jsonify({"error": "Authentication required"}), 401
    return jsonify({"user": current_user.to_dict()})
