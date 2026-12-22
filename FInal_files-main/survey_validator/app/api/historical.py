from flask import Blueprint, jsonify, request

from ..auth.access import survey_access_error
from ..auth.decorators import require_role
from ..extensions import db
from ..models.survey import HistoricalPremium, Scenario, SurveyUpload

bp = Blueprint("historical", __name__)


@bp.get("/comparisons")
@require_role("Analyst", "Reviewer", "Administrator")
def comparisons():
    upload_id = request.args.get("upload_id", type=int)
    if upload_id is None:
        return jsonify({"error": "upload_id is required"}), 400
    upload = db.session.get(SurveyUpload, upload_id)
    if upload is None:
        return jsonify({"error": "Survey upload not found"}), 404
    access_error = survey_access_error(upload)
    if access_error:
        return access_error

    scenarios = Scenario.query.filter_by(upload_id=upload_id).order_by(Scenario.scenario_code).all()
    results = []
    for scenario in scenarios:
        current_run = next(
            (run for run in sorted(scenario.rating_runs, key=lambda item: item.id, reverse=True)
             if run.status == "Completed"),
            None,
        )
        history = (
            HistoricalPremium.query
            .filter_by(scenario_code=scenario.scenario_code)
            .order_by(HistoricalPremium.id.desc())
            .all()
        )
        for record in history:
            current_premium = current_run.output_premium if current_run else None
            change_amount = (
                round(current_premium - record.prior_premium, 2)
                if current_premium is not None and record.prior_premium is not None
                else None
            )
            change_percent = (
                round((change_amount / record.prior_premium) * 100, 1)
                if change_amount is not None and record.prior_premium
                else None
            )
            results.append({
                "scenario_code": scenario.scenario_code,
                "current_premium": current_premium,
                "historical": record.to_dict(),
                "change_amount": change_amount,
                "change_percent": change_percent,
                "current_scenario": scenario.to_dict(),
                "current_run": current_run.to_dict() if current_run else None,
                "calculation_trace": (
                    [step.to_dict() for step in sorted(
                        current_run.traces, key=lambda item: item.step_order
                    )]
                    if current_run else []
                ),
            })
    return jsonify({"comparisons": results, "synthetic_data": True})
