from ..extensions import db
from ..models.survey import Scenario, AnomalyException, RatingRun, HistoricalPremium
from ..audit import record_event


def run_anomaly_checks(scenario: Scenario, actor_id: int | None, threshold: float = 0.15) -> list[dict]:
    findings = []
    existing_rule_ids = {a.rule_id for a in scenario.anomalies}

    latest_run = (RatingRun.query
                  .filter_by(scenario_id=scenario.id, status="Completed")
                  .order_by(RatingRun.id.desc())
                  .first())

    if latest_run and latest_run.output_premium:
        hist = (HistoricalPremium.query
                .filter_by(scenario_code=scenario.scenario_code)
                .order_by(HistoricalPremium.id.desc())
                .first())
        if hist and hist.prior_premium:
            movement = abs(latest_run.output_premium - hist.prior_premium) / hist.prior_premium
            if movement > threshold:
                if "AN01" not in existing_rule_ids:
                    _create_anomaly(scenario, "AN01", "Unusual premium movement",
                                    "output_premium",
                                    f"{latest_run.output_premium:.2f} vs prior {hist.prior_premium:.2f}",
                                    f"Movement {movement*100:.1f}% exceeds threshold {threshold*100:.0f}%",
                                    False, actor_id)
                findings.append({"rule_id": "AN01", "movement_pct": round(movement * 100, 1)})

    return findings


def _create_anomaly(scenario, rule_id, exception_type, affected_field,
                    observed_value, expected_behavior, is_blocking, actor_id):
    exc = AnomalyException(
        scenario_id=scenario.id,
        upload_id=scenario.upload_id,
        rule_id=rule_id,
        exception_type=exception_type,
        severity="High",
        affected_field=affected_field,
        observed_value=observed_value,
        expected_behavior=expected_behavior,
        is_blocking=is_blocking,
        status="Open",
    )
    db.session.add(exc)
    db.session.flush()
    record_event("Scenario", scenario.id, f"anomaly_detected_{rule_id}", actor_id,
                 f"{exception_type}: {observed_value}")
