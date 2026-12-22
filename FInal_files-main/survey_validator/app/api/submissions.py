from flask import Blueprint, jsonify
from flask_login import current_user
from sqlalchemy import and_, or_

from ..auth.access import can_access_survey
from ..auth.decorators import require_role
from ..extensions import db
from ..models.survey import AuditEvent, SubmissionTemplate, SurveyUpload
from ..models.user import User

bp = Blueprint("submissions", __name__)


def _submission_summary(template: SubmissionTemplate) -> dict:
    upload = template.upload
    analyst = db.session.get(User, upload.created_by_id) if upload.created_by_id else None
    correction = (
        AuditEvent.query.filter_by(
            entity_type="SubmissionTemplate",
            entity_id=template.id,
            action="corrections_requested",
        )
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .first()
    )
    return {
        "template_id": template.id,
        "version": template.version,
        "status": template.status,
        "created_at": template.generated_at.isoformat() if template.generated_at else None,
        "survey": upload.to_dict(),
        "analyst": analyst.username if analyst else "Unknown analyst",
        "decision": template.approval.to_dict() if template.approval else None,
        "correction_comment": correction.detail if correction else None,
    }


@bp.get("")
@require_role("Analyst", "Reviewer", "Administrator")
def list_submissions():
    templates = (
        SubmissionTemplate.query
        .order_by(SubmissionTemplate.generated_at.desc(), SubmissionTemplate.id.desc())
        .all()
    )
    visible = [
        _submission_summary(template)
        for template in templates
        if can_access_survey(template.upload)
    ]
    return jsonify({"submissions": visible})


@bp.get("/dashboard")
@require_role("Analyst")
def analyst_dashboard():
    uploads = (
        SurveyUpload.query
        .filter_by(created_by_id=current_user.id)
        .order_by(SurveyUpload.created_at.desc(), SurveyUpload.id.desc())
        .all()
    )
    documents = [document for upload in uploads for document in upload.documents]
    scenarios = [scenario for upload in uploads for scenario in upload.scenarios]
    exceptions = [exception for scenario in scenarios for exception in scenario.anomalies]
    templates = [template for upload in uploads for template in upload.templates]
    completed_scenario_ids = {
        scenario.id
        for scenario in scenarios
        if any(run.status == "Completed" for run in scenario.rating_runs)
    }

    entity_ids = {
        "SurveyUpload": [upload.id for upload in uploads],
        "Document": [document.id for document in documents],
        "Scenario": [scenario.id for scenario in scenarios],
        "ScenarioMapping": [
            mapping.id for scenario in scenarios for mapping in scenario.mappings
        ],
        "RatingRun": [
            run.id for scenario in scenarios for run in scenario.rating_runs
        ],
        "AnomalyException": [exception.id for exception in exceptions],
        "ReviewerResolution": [
            exception.resolution.id
            for exception in exceptions if exception.resolution
        ],
        "SubmissionTemplate": [template.id for template in templates],
        "Approval": [
            template.approval.id
            for template in templates if template.approval
        ],
    }
    event_filters = [
        and_(
            AuditEvent.entity_type == entity_type,
            AuditEvent.entity_id.in_(ids),
        )
        for entity_type, ids in entity_ids.items() if ids
    ]
    recent_events = (
        AuditEvent.query.filter(or_(*event_filters))
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .limit(8)
        .all()
        if event_filters else []
    )

    return jsonify({
        "stats": {
            "survey_packets": len(uploads),
            "documents_uploaded": len(documents),
            "documents_processed": sum(
                document.status == "Extracted" for document in documents
            ),
            "scenarios_identified": len(scenarios),
            "successfully_rated_scenarios": len(completed_scenario_ids),
            "open_exceptions": sum(
                exception.status == "Open" for exception in exceptions
            ),
            "pending_approvals": sum(
                template.status == "Ready for Review" for template in templates
            ),
            "processing_status": uploads[0].status if uploads else "No packets uploaded",
        },
        "recent_activity": [event.to_dict() for event in recent_events],
    })


@bp.get("/admin/records")
@require_role("Administrator")
def list_admin_records():
    uploads = SurveyUpload.query.order_by(SurveyUpload.created_at.desc()).all()
    records = []
    for upload in uploads:
        latest = (
            SubmissionTemplate.query.filter_by(upload_id=upload.id)
            .order_by(SubmissionTemplate.id.desc())
            .first()
        )
        records.append({
            "survey": upload.to_dict(),
            "status": latest.status if latest else upload.status,
            "latest_version": latest.version if latest else None,
            "open_exceptions": sum(
                exception.status == "Open"
                for scenario in upload.scenarios
                for exception in scenario.anomalies
            ),
            "analyst": (
                db.session.get(User, upload.created_by_id).username
                if upload.created_by_id and db.session.get(User, upload.created_by_id)
                else "Unknown analyst"
            ),
        })
    return jsonify({"records": records})