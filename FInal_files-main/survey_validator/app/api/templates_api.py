from pathlib import Path

import fitz
from flask import Blueprint, current_app, jsonify, request, send_file
from flask_login import current_user

from ..audit import record_event
from ..auth.access import survey_access_error
from ..auth.decorators import require_role
from ..extensions import db
from ..models.survey import (
    AnomalyException,
    Approval,
    AuditEvent,
    HistoricalPremium,
    Scenario,
    ScenarioMapping,
    SubmissionTemplate,
    SurveyUpload,
    TemplateColumn,
    TemplateValue,
)
from ..validation.rules import REQUIRED_SCENARIO_FIELDS

bp = Blueprint("templates", __name__)

_TEMPLATE_COLUMNS = (
    "scenario_code",
    "driver_profile",
    "vehicle_year",
    "vehicle_type",
    "limits",
    "deductible",
    "discounts",
    "tier",
    "premium",
    "rating_mode",
    "rating_engine",
    "engine_version",
    "configuration_version",
)


def _template_dict(template: SubmissionTemplate) -> dict:
    exceptions = AnomalyException.query.filter_by(upload_id=template.upload_id).all()
    correction_event = (
        AuditEvent.query.filter(
            AuditEvent.entity_type == "SubmissionTemplate",
            AuditEvent.entity_id == template.id,
            AuditEvent.action == "corrections_requested",
        )
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .first()
    )
    return {
        "template": {
            **template.to_dict(),
            "correction_comment": correction_event.detail if correction_event else None,
        },
        "columns": [
            {"column_name": column.column_name, "column_order": column.column_order}
            for column in sorted(template.columns, key=lambda item: item.column_order or 0)
        ],
        "values": [value.to_dict() for value in template.values],
        "exceptions": [exception.to_dict() for exception in exceptions],
        "synthetic_data": True,
    }


@bp.post("/<int:survey_id>/generate")
@require_role("Analyst")
def generate_template(survey_id: int):
    upload = db.session.get(SurveyUpload, survey_id)
    if upload is None:
        return jsonify({"error": "Survey upload not found"}), 404
    access_error = survey_access_error(upload)
    if access_error:
        return access_error
    scenarios = Scenario.query.filter_by(upload_id=survey_id).order_by(Scenario.scenario_code).all()
    if not scenarios:
        return jsonify({"error": "Extract scenarios before generating a template"}), 422

    previous = (
        SubmissionTemplate.query.filter_by(upload_id=survey_id)
        .order_by(SubmissionTemplate.id.desc())
        .first()
    )
    version_number = int(previous.version) + 1 if previous and previous.version.isdigit() else 1
    template = SubmissionTemplate(
        upload_id=survey_id,
        version=str(version_number),
        status="Draft",
    )
    db.session.add(template)
    db.session.flush()

    for order, name in enumerate(_TEMPLATE_COLUMNS):
        db.session.add(TemplateColumn(
            template_id=template.id,
            column_name=name,
            column_order=order,
        ))

    for scenario in scenarios:
        latest_run = next(
            (run for run in sorted(scenario.rating_runs, key=lambda item: item.id, reverse=True)
             if run.status == "Completed"),
            None,
        )
        mapped_source = next(
            (mapping.source_instruction_id for mapping in scenario.mappings
             if mapping.source_instruction_id is not None),
            None,
        )
        values = {
            "scenario_code": scenario.scenario_code,
            "driver_profile": scenario.driver_profile,
            "vehicle_year": scenario.vehicle_year,
            "vehicle_type": scenario.vehicle_type,
            "limits": scenario.limits,
            "deductible": scenario.deductible,
            "discounts": scenario.discounts,
            "tier": scenario.tier,
            "premium": latest_run.output_premium if latest_run else None,
            "rating_mode": latest_run.engine_mode if latest_run else "NOT_RATED",
            "rating_engine": latest_run.config_version.engine_name if latest_run else None,
            "engine_version": latest_run.engine_version if latest_run else None,
            "configuration_version": (
                latest_run.config_version.version if latest_run else None
            ),
        }
        for column_name, value in values.items():
            db.session.add(TemplateValue(
                template_id=template.id,
                scenario_code=scenario.scenario_code,
                column_name=column_name,
                value="" if value is None else str(value),
                source_instruction_id=mapped_source,
                is_mapped=value is not None,
            ))

    record_event(
        "SubmissionTemplate", template.id, "template_generated",
        current_user.id, f"version={template.version}",
    )
    db.session.commit()
    return jsonify(_template_dict(template)), 201


@bp.get("/<int:template_id>")
@require_role("Analyst", "Reviewer", "Administrator")
def get_template(template_id: int):
    template = db.session.get(SubmissionTemplate, template_id)
    if template is None:
        return jsonify({"error": "Template not found"}), 404
    access_error = survey_access_error(template.upload)
    if access_error:
        return access_error
    return jsonify(_template_dict(template))


@bp.post("/<int:template_id>/submit-for-review")
@require_role("Analyst")
def submit_for_review(template_id: int):
    template = db.session.get(SubmissionTemplate, template_id)
    if template is None:
        return jsonify({"error": "Template not found"}), 404
    access_error = survey_access_error(template.upload)
    if access_error:
        return access_error
    if template.status != "Draft":
        return jsonify({"error": "Only draft templates can be submitted for review"}), 409
    template.status = "Ready for Review"
    record_event(
        "SubmissionTemplate", template.id, "submitted_for_review",
        current_user.id, f"version={template.version}",
    )
    db.session.commit()
    return jsonify({"template": template.to_dict()})


@bp.post("/<int:template_id>/return-for-corrections")
@require_role("Reviewer")
def return_for_corrections(template_id: int):
    template = db.session.get(SubmissionTemplate, template_id)
    if template is None:
        return jsonify({"error": "Template not found"}), 404
    access_error = survey_access_error(template.upload)
    if access_error:
        return access_error
    if template.status != "Ready for Review" or template.approval is not None:
        return jsonify({"error": "Only undecided review templates can be returned"}), 409

    payload = request.get_json(silent=True) or {}
    reason = str(payload.get("reason", "")).strip()
    if not reason:
        return jsonify({"error": "A reason for returning the template is required"}), 400

    template.status = "Correction Requested"
    record_event(
        "SubmissionTemplate", template.id, "corrections_requested",
        current_user.id, reason,
    )
    db.session.commit()
    return jsonify({"template": template.to_dict()})


def _approval_blockers(template: SubmissionTemplate) -> list[str]:
    blockers = []
    open_blocking = AnomalyException.query.filter_by(
        upload_id=template.upload_id, status="Open", is_blocking=True
    ).count()
    if open_blocking:
        blockers.append(f"{open_blocking} blocking exception(s) remain unresolved")

    scenarios = Scenario.query.filter_by(upload_id=template.upload_id).all()
    for scenario in scenarios:
        missing_fields = [
            field_name for field_name in REQUIRED_SCENARIO_FIELDS
            if not getattr(scenario, field_name)
        ]
        if missing_fields:
            blockers.append(
                f"{scenario.scenario_code} is missing required rating inputs: "
                + ", ".join(missing_fields)
            )
        mappings = ScenarioMapping.query.filter_by(scenario_id=scenario.id).all()
        if not mappings:
            blockers.append(f"{scenario.scenario_code} has no source-linked mapping")
        else:
            if any(mapping.source_instruction_id is None for mapping in mappings):
                blockers.append(f"{scenario.scenario_code} has a mapping without source evidence")
            unverified = [
                mapping.field_name for mapping in mappings
                if mapping.verification_status != "Verified"
            ]
            if unverified:
                blockers.append(
                    f"{scenario.scenario_code} mappings need confirmation: "
                    + ", ".join(sorted(unverified))
                )
    return blockers


def _build_final_report(template: SubmissionTemplate, approval: Approval) -> bytes:
    document = fitz.open()
    pages = []
    summary = [
        "PREMIUM SURVEY VALIDATION REPORT",
        "",
        "SYNTHETIC DATA ONLY — SIMULATED PREMIUM OUTPUT",
        f"Survey: {template.upload.survey_version or template.upload.name}",
        f"Source packet: {template.upload.name}",
        f"Effective date: {template.upload.effective_date or 'Not provided'}",
        f"Submission version: {template.version}",
        f"Final decision: {approval.decision}",
        f"Reviewed by: {current_user.username}",
        f"Decision date: {approval.decided_at.isoformat() if approval.decided_at else 'Not available'}",
        f"Reviewer comments: {approval.comment}",
        "",
        "This report summarizes the synthetic validation and review performed in this prototype.",
        "It is not a real insurance rate filing and does not update a live rating system.",
    ]
    pages.append(summary)

    values_by_scenario: dict[str, dict[str, str]] = {}
    for value in template.values:
        values_by_scenario.setdefault(value.scenario_code or "Unknown", {})[
            value.column_name or "Field"
        ] = value.value or "Not provided"
    for code, values in sorted(values_by_scenario.items()):
        lines = [f"SCENARIO {code}", ""]
        for field in _TEMPLATE_COLUMNS:
            if field == "scenario_code":
                continue
            lines.append(f"{field.replace('_', ' ').title()}: {values.get(field, 'Not provided')}")
        history = (
            HistoricalPremium.query.filter_by(scenario_code=code)
            .order_by(HistoricalPremium.id.desc())
            .first()
        )
        try:
            current_premium = float(values["premium"])
        except (KeyError, ValueError):
            current_premium = None
        if history and history.prior_premium is not None:
            lines.extend([
                (
                    f"Prior synthetic premium ({history.survey.survey_version}): "
                    f"${history.prior_premium:,.2f}"
                ),
                (
                    f"Current simulated premium: ${current_premium:,.2f}"
                    if current_premium is not None
                    else "Current simulated premium: Not rated"
                ),
                (
                    f"Change: ${current_premium - history.prior_premium:+,.2f}"
                    if current_premium is not None
                    else "Change: Not available"
                ),
                "Prior value is a synthetic reference; no causal attribution is implied.",
            ])
        else:
            lines.append("Historical premium comparison: No structured prior reference available.")
        pages.append(lines)

    exceptions = AnomalyException.query.filter_by(upload_id=template.upload_id).order_by(
        AnomalyException.id
    ).all()
    if exceptions:
        pages.append(["VALIDATION FINDINGS", ""] + [
            f"{item.scenario.scenario_code if item.scenario else 'Survey'} · "
            f"{item.severity} · {item.status} · {item.exception_type}: "
            f"{item.expected_behavior}"
            for item in exceptions
        ])
    else:
        pages.append(["VALIDATION FINDINGS", "", "No validation findings were recorded."])

    for page_number, lines in enumerate(pages, start=1):
        page = document.new_page(width=612, height=792)
        page.insert_text((48, 48), "MIRANOVA · SURVEY OPERATIONS", fontsize=9, color=(0.1, 0.5, 0.45))
        page.insert_textbox(
            fitz.Rect(48, 76, 564, 730),
            "\n".join(lines),
            fontsize=10,
            lineheight=1.45,
            fontname="helv",
            color=(0.12, 0.17, 0.22),
        )
        page.insert_text((48, 760), f"FINAL VALIDATION REPORT · {page_number}/{len(pages)}", fontsize=8)
    pdf_data = document.tobytes()
    document.close()
    return pdf_data


def _final_report_path(template: SubmissionTemplate) -> Path:
    report_directory = Path(current_app.config["UPLOAD_FOLDER"]).resolve() / "reports"
    report_directory.mkdir(parents=True, exist_ok=True)
    return report_directory / f"survey-validation-{template.id}.pdf"


@bp.post("/<int:template_id>/approve")
@require_role("Reviewer")
def approve_template(template_id: int):
    template = db.session.get(SubmissionTemplate, template_id)
    if template is None:
        return jsonify({"error": "Template not found"}), 404
    access_error = survey_access_error(template.upload)
    if access_error:
        return access_error
    if template.status != "Ready for Review":
        return jsonify({"error": "Template is not ready for review"}), 409
    if template.approval is not None:
        return jsonify({"error": "This template version already has a decision"}), 409

    payload = request.get_json()
    comment = payload.get("comment", "").strip()
    if not comment:
        return jsonify({"error": "Reviewer comments are required"}), 400
    blockers = _approval_blockers(template)
    if blockers:
        return jsonify({"error": "Approval requirements are not met", "blockers": blockers}), 422

    approval = Approval(
        template_id=template.id,
        reviewer_id=current_user.id,
        decision="Approved",
        comment=comment,
        template_version_snapshot=template.version,
    )
    db.session.add(approval)
    template.status = "Approved"
    db.session.flush()
    report_path = _final_report_path(template)
    try:
        report_path.write_bytes(_build_final_report(template, approval))
    except OSError:
        db.session.rollback()
        current_app.logger.exception("Unable to store final validation report")
        return jsonify({"error": "Approval could not be completed because the final report could not be stored"}), 500
    record_event(
        "SubmissionTemplate", template.id, "approved",
        current_user.id, f"version={template.version}; comment={comment}",
    )
    record_event(
        "SubmissionTemplate", template.id, "final_report_generated",
        current_user.id, "Final synthetic validation report stored",
    )
    db.session.commit()
    return jsonify({"template": template.to_dict(), "approval": approval.to_dict()})


@bp.get("/<int:template_id>/report")
@require_role("Analyst", "Reviewer", "Administrator")
def download_final_report(template_id: int):
    template = db.session.get(SubmissionTemplate, template_id)
    if template is None:
        return jsonify({"error": "Template not found"}), 404
    access_error = survey_access_error(template.upload)
    if access_error:
        return access_error
    if template.status != "Approved" or template.approval is None:
        return jsonify({"error": "Final report is available only after approval"}), 409
    report_path = _final_report_path(template)
    if not report_path.is_file():
        return jsonify({"error": "The stored final report is unavailable"}), 404
    record_event(
        "SubmissionTemplate", template.id, "final_report_downloaded",
        current_user.id, "Final synthetic validation report downloaded",
    )
    db.session.commit()
    return send_file(
        report_path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"survey-validation-v{template.version}.pdf",
    )


@bp.post("/<int:template_id>/reject")
@require_role("Reviewer")
def reject_template(template_id: int):
    template = db.session.get(SubmissionTemplate, template_id)
    if template is None:
        return jsonify({"error": "Template not found"}), 404
    access_error = survey_access_error(template.upload)
    if access_error:
        return access_error
    if template.status != "Ready for Review":
        return jsonify({"error": "Template is not ready for review"}), 409
    if template.approval is not None:
        return jsonify({"error": "This template version already has a decision"}), 409

    payload = request.get_json()
    comment = payload.get("comment", "").strip()
    if not comment:
        return jsonify({"error": "A rejection reason is required"}), 400
    approval = Approval(
        template_id=template.id,
        reviewer_id=current_user.id,
        decision="Rejected",
        comment=comment,
        template_version_snapshot=template.version,
    )
    db.session.add(approval)
    template.status = "Rejected"
    record_event(
        "SubmissionTemplate", template.id, "rejected",
        current_user.id, f"version={template.version}; reason={comment}",
    )
    db.session.commit()
    return jsonify({"template": template.to_dict(), "approval": approval.to_dict()})
