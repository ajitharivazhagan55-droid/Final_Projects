from flask import Blueprint, jsonify, request
from flask_login import current_user

from ..audit import record_event
from ..auth.access import survey_access_error
from ..auth.decorators import require_role
from ..extensions import db
from ..models.survey import ScenarioMapping, SourceInstruction

bp = Blueprint("mappings", __name__)

_VERIFICATION_STATES = {"Unverified", "Needs Review", "Verified"}


@bp.patch("/<int:mapping_id>")
@require_role("Analyst")
def update_mapping(mapping_id: int):
    mapping = db.session.get(ScenarioMapping, mapping_id)
    if mapping is None:
        return jsonify({"error": "Scenario mapping not found"}), 404
    upload = mapping.scenario.upload
    access_error = survey_access_error(upload)
    if access_error:
        return access_error
    if any(template.status in {"Ready for Review", "Approved"} for template in upload.templates):
        return jsonify({"error": "Mappings are frozen for a submitted or approved template"}), 409

    payload = request.get_json()
    allowed = {"mapped_value", "source_instruction_id", "confidence",
               "verification_status", "reviewer_comment"}
    unknown = set(payload) - allowed
    if unknown:
        return jsonify({"error": "Unsupported mapping fields", "fields": sorted(unknown)}), 400

    old_value = mapping.mapped_value
    if "mapped_value" in payload:
        raw_value = payload["mapped_value"]
        value = "" if raw_value is None else str(raw_value).strip()
        if mapping.field_name == "vehicle_year":
            try:
                scenario_value = int(value) if value else None
            except ValueError:
                return jsonify({"error": "vehicle_year must be a whole number"}), 400
        elif mapping.field_name in {
            "driver_profile", "vehicle_type", "limits", "deductible", "discounts", "tier",
        }:
            scenario_value = value or None
        else:
            scenario_value = None
        mapping.mapped_value = value or None
        if mapping.field_name in {
            "driver_profile", "vehicle_year", "vehicle_type", "limits",
            "deductible", "discounts", "tier",
        }:
            setattr(mapping.scenario, mapping.field_name, scenario_value)
            mapping.scenario.status = "Needs Review"
            if old_value != mapping.mapped_value and "verification_status" not in payload:
                mapping.verification_status = "Needs Review"
    if "source_instruction_id" in payload:
        source_id = payload["source_instruction_id"]
        if source_id is None:
            mapping.source_instruction_id = None
            mapping.source_text = None
        else:
            instruction = db.session.get(SourceInstruction, source_id)
            if instruction is None or instruction.document.upload_id != mapping.scenario.upload_id:
                return jsonify({"error": "Source instruction must belong to this survey"}), 400
            mapping.source_instruction_id = instruction.id
            mapping.source_text = instruction.source_text
    if "confidence" in payload:
        try:
            confidence = float(payload["confidence"])
        except (TypeError, ValueError):
            return jsonify({"error": "confidence must be a number from 0 to 1"}), 400
        if not 0 <= confidence <= 1:
            return jsonify({"error": "confidence must be a number from 0 to 1"}), 400
        mapping.confidence = confidence
    if "verification_status" in payload:
        status = payload["verification_status"]
        if status not in _VERIFICATION_STATES:
            return jsonify({"error": "Invalid verification_status"}), 400
        if status == "Verified" and mapping.source_instruction_id is None:
            return jsonify({"error": "A source citation is required before verification"}), 422
        mapping.verification_status = status
    if "reviewer_comment" in payload:
        mapping.reviewer_comment = str(payload["reviewer_comment"])

    for template in upload.templates:
        if template.status == "Draft":
            template.status = "Stale"
    record_event(
        "ScenarioMapping", mapping.id, "mapping_updated",
        current_user.id,
        f"field={mapping.field_name}; old={old_value}; new={mapping.mapped_value}",
    )
    db.session.commit()
    return jsonify({"mapping": mapping.to_dict(), "updated_by": current_user.username})
