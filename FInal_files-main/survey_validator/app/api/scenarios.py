from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user

from ..anomaly.detector import run_anomaly_checks
from ..audit import record_event
from ..auth.access import can_access_survey, survey_access_error
from ..auth.decorators import require_role
from ..extensions import db
from ..models.survey import (
    AnomalyException,
    RatingRun,
    ReviewerResolution,
    Scenario,
    SourceInstruction,
)
from ..rating.engine import ENGINE_MODES, run_rating
from ..validation.rules import run_validation

bp = Blueprint("scenarios", __name__)


@bp.get("")
@require_role("Analyst", "Reviewer", "Administrator")
def list_scenarios():
    query = Scenario.query.order_by(Scenario.upload_id, Scenario.scenario_code)
    upload_id = request.args.get("upload_id", type=int)
    if upload_id is not None:
        query = query.filter_by(upload_id=upload_id)
    return jsonify({
        "scenarios": [
            scenario.to_dict() for scenario in query.all()
            if can_access_survey(scenario.upload)
        ]
    })


@bp.get("/<int:scenario_id>")
@require_role("Analyst", "Reviewer", "Administrator")
def get_scenario(scenario_id: int):
    scenario = db.session.get(Scenario, scenario_id)
    if scenario is None:
        return jsonify({"error": "Scenario not found"}), 404
    access_error = survey_access_error(scenario.upload)
    if access_error:
        return access_error
    mappings = []
    for mapping in scenario.mappings:
        item = mapping.to_dict()
        instruction = db.session.get(SourceInstruction, mapping.source_instruction_id)
        if instruction:
            item["source"] = {
                "page_number": instruction.page_number,
                "section_ref": instruction.section_ref,
                "document_name": instruction.document.filename,
            }
        mappings.append(item)
    return jsonify({
        "scenario": scenario.to_dict(),
        "mappings": mappings,
        "exceptions": [exception.to_dict() for exception in scenario.anomalies],
    })


@bp.post("/<int:scenario_id>/validate")
@require_role("Analyst")
def validate_scenario(scenario_id: int):
    scenario = db.session.get(Scenario, scenario_id)
    if scenario is None:
        return jsonify({"error": "Scenario not found"}), 404
    access_error = survey_access_error(scenario.upload)
    if access_error:
        return access_error

    threshold = current_app.config["SURVEY_PREMIUM_MOVEMENT_THRESHOLD"]
    findings = run_validation(
        scenario, current_user.id, threshold,
        current_app.config["SYNTHETIC_MIN_VEHICLE_YEAR"],
        current_app.config["SYNTHETIC_MAX_VEHICLE_YEAR"],
    )
    findings.extend(run_anomaly_checks(scenario, current_user.id, threshold))
    db.session.commit()
    return jsonify({
        "scenario_id": scenario.id,
        "findings": findings,
        "exceptions": [exception.to_dict() for exception in scenario.anomalies],
    })


@bp.post("/<int:scenario_id>/rate")
@require_role("Analyst")
def rate_scenario(scenario_id: int):
    scenario = db.session.get(Scenario, scenario_id)
    if scenario is None:
        return jsonify({"error": "Scenario not found"}), 404
    access_error = survey_access_error(scenario.upload)
    if access_error:
        return access_error

    threshold = current_app.config["SURVEY_PREMIUM_MOVEMENT_THRESHOLD"]
    run_validation(
        scenario, current_user.id, threshold,
        current_app.config["SYNTHETIC_MIN_VEHICLE_YEAR"],
        current_app.config["SYNTHETIC_MAX_VEHICLE_YEAR"],
    )
    open_blockers = AnomalyException.query.filter_by(
        scenario_id=scenario.id, status="Open", is_blocking=True
    ).all()
    if open_blockers:
        db.session.commit()
        return jsonify({
            "error": "Rating is blocked until blocking exceptions are resolved",
            "exceptions": [exception.to_dict() for exception in open_blockers],
        }), 422

    engine_mode = current_app.config.get(
        "RATING_ENGINE_MODE", "SIMULATED_RATING_ENGINE"
    )
    if engine_mode not in ENGINE_MODES:
        return jsonify({
            "error": (
                f"Configured rating mode '{engine_mode}' is unavailable. "
                "Choose the simulated or local mocked mode."
            )
        }), 503

    run = run_rating(scenario, current_user.id, engine_mode)
    run_anomaly_checks(scenario, current_user.id, threshold)
    db.session.commit()
    provenance = ENGINE_MODES[engine_mode]["label"]
    return jsonify({
        "rating_run": run.to_dict(),
        "calculation_trace": [trace.to_dict() for trace in run.traces],
        "label": f"{provenance} — local synthetic rating output; not real insurer output",
    })


@bp.get("/<int:scenario_id>/calculation-trace")
@require_role("Analyst", "Reviewer", "Administrator")
def get_calculation_trace(scenario_id: int):
    scenario = db.session.get(Scenario, scenario_id)
    if scenario is None:
        return jsonify({"error": "Scenario not found"}), 404
    access_error = survey_access_error(scenario.upload)
    if access_error:
        return access_error
    run = (
        RatingRun.query.filter_by(scenario_id=scenario_id)
        .order_by(RatingRun.id.desc())
        .first()
    )
    if run is None:
        return jsonify({"error": "No rating run exists for this scenario"}), 404
    return jsonify({
        "rating_run": run.to_dict(),
        "calculation_trace": [trace.to_dict() for trace in run.traces],
    })


@bp.post("/<int:scenario_id>/exceptions/<int:exception_id>/resolve")
@require_role("Reviewer")
def resolve_exception(scenario_id: int, exception_id: int):
    scenario = db.session.get(Scenario, scenario_id)
    exception = db.session.get(AnomalyException, exception_id)
    if scenario is None or exception is None or exception.scenario_id != scenario_id:
        return jsonify({"error": "Scenario exception not found"}), 404
    access_error = survey_access_error(scenario.upload)
    if access_error:
        return access_error
    if exception.status != "Open":
        return jsonify({"error": "Exception is not open"}), 409

    payload = request.get_json()
    comment = payload.get("comment", "").strip()
    if not comment:
        return jsonify({"error": "A resolution comment is required"}), 400

    exception.status = "Resolved"
    db.session.add(ReviewerResolution(
        exception_id=exception.id,
        resolved_by_id=current_user.id,
        resolution_comment=comment,
    ))
    record_event(
        "AnomalyException", exception.id, "exception_resolved",
        current_user.id, comment,
    )
    db.session.commit()
    return jsonify({"exception": exception.to_dict()})
