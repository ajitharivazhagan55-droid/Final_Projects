from functools import wraps

from flask import jsonify
from flask_login import current_user, logout_user


def require_role(*roles: str):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated:
                return jsonify({"error": "Authentication required"}), 401
            if not current_user.is_active:
                logout_user()
                return jsonify({"error": "Authentication required"}), 401
            if not current_user.has_role(*roles):
                return jsonify({"error": "Insufficient permissions"}), 403
            return f(*args, **kwargs)
        return decorated
    return decorator
