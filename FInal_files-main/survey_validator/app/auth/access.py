from flask import jsonify
from flask_login import current_user

_REVIEWABLE_STATUSES = {
    "Ready for Review",
    "Correction Requested",
    "Approved",
    "Rejected",
}


def can_access_survey(upload) -> bool:
    if not current_user.is_authenticated or not current_user.is_active:
        return False
    if current_user.has_role("Administrator"):
        return True
    if current_user.has_role("Analyst"):
        return upload.created_by_id == current_user.id
    if current_user.has_role("Reviewer"):
        return any(template.status in _REVIEWABLE_STATUSES for template in upload.templates)
    return False


def survey_access_error(upload):
    if can_access_survey(upload):
        return None
    return jsonify({"error": "Survey upload not found"}), 404
