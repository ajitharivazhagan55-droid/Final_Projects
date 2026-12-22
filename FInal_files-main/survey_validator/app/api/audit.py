from flask import Blueprint, jsonify, request
from sqlalchemy import and_, or_

from ..auth.access import survey_access_error
from ..auth.decorators import require_role
from ..extensions import db
from ..models.survey import (
    AnomalyException,
    AuditEvent,
    Document,
    ExtractedRequirement,
    HistoricalPremium,
    SourceInstruction,
    SurveyUpload,
)

bp = Blueprint("audit", __name__)


def _mapping_replay(mapping) -> dict:
    instruction = db.session.get(SourceInstruction, mapping.source_instruction_id)
    source = None
    if instruction is not None:
        source = {
            "page_number": instruction.page_number,
            "section_ref": instruction.section_ref,
            "document_name": instruction.document.filename,
            "source_text": instruction.source_text,
        }
    return {**mapping.to_dict(), "source": source}


def _instruction_ref(instruction: SourceInstruction | None) -> dict | None:
    if instruction is None:
        return None
    return {
        "page_number": instruction.page_number,
        "section_ref": instruction.section_ref,
        "document_name": instruction.document.filename,
        "source_text": instruction.source_text,
    }


def _exception_replay(exception: AnomalyException) -> dict:
    return {
        **exception.to_dict(),
        "resolution": (
            exception.resolution.to_dict() if exception.resolution else None
        ),
    }


def _upload_replay(upload: SurveyUpload) -> dict:
    documents = sorted(upload.documents, key=lambda item: item.id)
    scenarios = sorted(upload.scenarios, key=lambda item: item.scenario_code)
    templates = sorted(upload.templates, key=lambda item: item.id)
    scenario_codes = [scenario.scenario_code for scenario in scenarios]
    historical_records = HistoricalPremium.query.filter(
        HistoricalPremium.scenario_code.in_(scenario_codes)
    ).order_by(HistoricalPremium.id).all()
    exceptions = AnomalyException.query.filter_by(
        upload_id=upload.id
    ).order_by(AnomalyException.id).all()

    return {
        "upload": upload.to_dict(),
        "documents": [
            {
                "document": document.to_dict(),
                "source_instructions": [
                    instruction.to_dict()
                    for instruction in sorted(
                        document.instructions, key=lambda item: item.page_number or 0
                    )
                ],
            }
            for document in documents
        ],
        "requirements": [
            {
                **requirement.to_dict(),
                "source": _instruction_ref(db.session.get(
                    SourceInstruction,
                    requirement.source_instruction_id,
                )),
            }
            for requirement in ExtractedRequirement.query.filter_by(
                upload_id=upload.id
            ).order_by(ExtractedRequirement.id)
        ],
        "historical_records": [
            {"scenario_code": item.scenario_code, **item.to_dict()}
            for item in historical_records
        ],
        "scenarios": [
            {
                "scenario": scenario.to_dict(),
                "mappings": [
                    _mapping_replay(mapping)
                    for mapping in sorted(
                        scenario.mappings, key=lambda item: item.field_name
                    )
                ],
                "rating_runs": [
                    {
                        "rating_run": run.to_dict(),
                        "configuration": (
                            {
                                "version": run.config_version.version,
                                "engine_name": run.config_version.engine_name,
                                "effective_date": run.config_version.effective_date,
                                "base_premium": run.config_version.base_premium,
                                "age_factor_young": run.config_version.age_factor_young,
                                "age_factor_experienced": run.config_version.age_factor_experienced,
                                "suv_factor": run.config_version.suv_factor,
                                "higher_limits_factor": run.config_version.higher_limits_factor,
                                "home_discount": run.config_version.home_discount,
                            }
                            if run.config_version else None
                        ),
                        "inputs": [
                            {
                                "field_name": item.field_name,
                                "field_value": item.field_value,
                            }
                            for item in run.input_values
                        ],
                        "outputs": [
                            {
                                "field_name": item.field_name,
                                "field_value": item.field_value,
                            }
                            for item in run.output_values
                        ],
                        "calculation_trace": [
                            item.to_dict()
                            for item in sorted(
                                run.traces, key=lambda item: item.step_order or 0
                            )
                        ],
                    }
                    for run in sorted(
                        scenario.rating_runs, key=lambda item: item.id
                    )
                ],
                "exceptions": [
                    _exception_replay(exception)
                    for exception in sorted(
                        scenario.anomalies, key=lambda item: item.id
                    )
                ],
            }
            for scenario in scenarios
        ],
        "templates": [
            {
                "template": template.to_dict(),
                "columns": [
                    {
                        "column_name": column.column_name,
                        "column_order": column.column_order,
                    }
                    for column in sorted(
                        template.columns, key=lambda item: item.column_order or 0
                    )
                ],
                "values": [
                    {
                        **value.to_dict(),
                        "source": _instruction_ref(db.session.get(
                            SourceInstruction,
                            value.source_instruction_id,
                        )),
                    }
                    for value in sorted(
                        template.values,
                        key=lambda item: (item.scenario_code or "", item.column_name or ""),
                    )
                ],
                "approval": (
                    template.approval.to_dict() if template.approval else None
                ),
            }
            for template in templates
        ],
        "exceptions": [_exception_replay(exception) for exception in exceptions],
    }


@bp.get("")
@require_role("Analyst", "Reviewer", "Administrator")
def get_upload_audit():
    upload_id = request.args.get("upload_id", type=int)
    if upload_id is None:
        return jsonify({"error": "upload_id is required"}), 400
    upload = db.session.get(SurveyUpload, upload_id)
    if upload is None:
        return jsonify({"error": "Survey upload not found"}), 404
    access_error = survey_access_error(upload)
    if access_error:
        return access_error

    scenarios = list(upload.scenarios)
    mappings = [mapping for scenario in scenarios for mapping in scenario.mappings]
    rating_runs = [run for scenario in scenarios for run in scenario.rating_runs]
    exceptions = list(
        AnomalyException.query.filter_by(upload_id=upload_id).all()
    )
    templates = list(upload.templates)
    entity_ids = {
        "SurveyUpload": [upload.id],
        "Document": [item.id for item in Document.query.filter_by(upload_id=upload_id)],
        "Scenario": [item.id for item in scenarios],
        "ScenarioMapping": [item.id for item in mappings],
        "RatingRun": [item.id for item in rating_runs],
        "AnomalyException": [item.id for item in exceptions],
        "ReviewerResolution": [
            item.resolution.id for item in exceptions if item.resolution
        ],
        "SubmissionTemplate": [item.id for item in templates],
        "Approval": [item.approval.id for item in templates if item.approval],
    }
    conditions = [
        and_(AuditEvent.entity_type == entity_type, AuditEvent.entity_id.in_(ids))
        for entity_type, ids in entity_ids.items() if ids
    ]
    events = (
        AuditEvent.query.filter(or_(*conditions))
        .order_by(AuditEvent.occurred_at, AuditEvent.id)
        .all()
        if conditions else []
    )
    return jsonify({
        "events": [event.to_dict() for event in events],
        "replay": _upload_replay(upload),
    })


@bp.get("/<int:entity_id>")
@require_role("Administrator")
def get_audit(entity_id: int):
    query = AuditEvent.query.filter_by(entity_id=entity_id)
    entity_type = request.args.get("entity_type")
    if entity_type:
        query = query.filter_by(entity_type=entity_type)
    events = query.order_by(AuditEvent.occurred_at, AuditEvent.id).all()
    return jsonify({"events": [event.to_dict() for event in events]})
