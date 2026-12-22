from flask import Blueprint, jsonify
from flask_login import current_user

from ..auth.decorators import require_role
from ..extensions import db
from ..models.survey import (
    AnomalyException,
    Approval,
    AuditEvent,
    SubmissionTemplate,
)
from ..models.user import User

bp = Blueprint("reviews", __name__)


def _review_item(template: SubmissionTemplate) -> dict:
    upload = template.upload
    analyst = db.session.get(User, upload.created_by_id) if upload.created_by_id else None
    submitted_event = (
        AuditEvent.query.filter_by(
            entity_type="SubmissionTemplate",
            entity_id=template.id,
            action="submitted_for_review",
        )
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .first()
    )
    exceptions = AnomalyException.query.filter_by(upload_id=upload.id, status="Open").all()
    return {
        "template_id": template.id,
        "version": template.version,
        "status": template.status,
        "survey": upload.to_dict(),
        "analyst": analyst.username if analyst else "Unknown analyst",
        "submitted_at": (
            submitted_event.occurred_at.isoformat()
            if submitted_event else template.generated_at.isoformat()
        ),
        "scenario_count": len(upload.scenarios),
        "open_exceptions": len(exceptions),
        "blocking_exceptions": sum(exception.is_blocking for exception in exceptions),
        "decision": template.approval.to_dict() if template.approval else None,
    }


@bp.get("/queue")
@require_role("Reviewer")
def review_queue():
    pending = (
        SubmissionTemplate.query.filter_by(status="Ready for Review")
        .order_by(SubmissionTemplate.generated_at, SubmissionTemplate.id)
        .all()
    )
    decisions = (
        Approval.query.filter_by(reviewer_id=current_user.id)
        .order_by(Approval.decided_at.desc(), Approval.id.desc())
        .limit(10)
        .all()
    )
    pending_items = [_review_item(template) for template in pending]
    return jsonify({
        "pending": pending_items,
        "history": [_review_item(approval.template) for approval in decisions],
        "stats": {
            "pending_reviews": len(pending_items),
            "blocking_exceptions": sum(
                item["blocking_exceptions"] for item in pending_items
            ),
            "completed_reviews": Approval.query.filter_by(
                reviewer_id=current_user.id
            ).count(),
            "rejected_reviews": Approval.query.filter_by(
                reviewer_id=current_user.id, decision="Rejected"
            ).count(),
        },
    })
