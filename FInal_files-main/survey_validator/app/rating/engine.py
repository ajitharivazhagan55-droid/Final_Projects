from ..extensions import db
from ..models.survey import (
    Scenario, RatingRun, RatingConfigurationVersion,
    RatingInputValue, RatingOutputValue, CalculationTrace
)
from ..audit import record_event

ENGINE_NAME = "Miranova Deterministic Survey Simulator"
ENGINE_VERSION = "1.0.0"
MOCK_ENGINE_NAME = "Miranova Mock Rating Adapter"
MOCK_ENGINE_VERSION = "MOCK-1.0"
ENGINE_MODES = {
    "SIMULATED_RATING_ENGINE": {
        "name": ENGINE_NAME,
        "version": ENGINE_VERSION,
        "label": "SIMULATED",
    },
    "MOCKED_RATING_ENGINE": {
        "name": MOCK_ENGINE_NAME,
        "version": MOCK_ENGINE_VERSION,
        "label": "MOCKED",
    },
}


def _get_or_create_config(engine_name: str) -> RatingConfigurationVersion:
    cfg = RatingConfigurationVersion.query.filter_by(
        version="1.0",
        engine_name=engine_name,
    ).first()
    if not cfg:
        cfg = RatingConfigurationVersion(
            version="1.0",
            engine_name=engine_name,
            effective_date="2027-01-01",
            base_premium=1000.0,
            age_factor_young=1.45,
            age_factor_experienced=0.90,
            suv_factor=1.15,
            higher_limits_factor=1.20,
            home_discount=0.95,
        )
        db.session.add(cfg)
        db.session.flush()
    return cfg


def run_rating(
    scenario: Scenario,
    actor_id: int | None,
    engine_mode: str = "SIMULATED_RATING_ENGINE",
) -> RatingRun:
    engine = ENGINE_MODES.get(engine_mode)
    if engine is None:
        raise ValueError(
            "Supported rating modes are SIMULATED_RATING_ENGINE and MOCKED_RATING_ENGINE"
        )
    cfg = _get_or_create_config(engine["name"])

    run = RatingRun(
        scenario_id=scenario.id,
        config_version_id=cfg.id,
        engine_mode=engine_mode,
        engine_version=engine["version"],
        status="Running",
    )
    db.session.add(run)
    db.session.flush()

    premium, traces, inputs, outputs = _calculate(scenario, cfg, engine, engine_mode)

    for inp in inputs:
        db.session.add(RatingInputValue(run_id=run.id, field_name=inp[0], field_value=str(inp[1])))
    for outp in outputs:
        db.session.add(RatingOutputValue(run_id=run.id, field_name=outp[0], field_value=str(outp[1])))
    for t in traces:
        db.session.add(CalculationTrace(
            run_id=run.id,
            step_order=t["step"],
            step_name=t["name"],
            factor_name=t["factor"],
            factor_value=t["value"],
            running_premium=t["running"],
            note=t.get("note", ""),
        ))

    run.output_premium = round(premium, 2)
    run.status = "Completed"
    db.session.flush()

    record_event("Scenario", scenario.id, "rating_run_completed", actor_id,
                 f"engine_mode={engine_mode} premium={premium:.2f} config_version={cfg.version}")
    return run


def _calculate(
    scenario: Scenario,
    cfg: RatingConfigurationVersion,
    engine: dict,
    engine_mode: str,
):
    premium = cfg.base_premium
    traces = []
    inputs = []
    outputs = []
    step = 1
    label = engine["label"]

    inputs.append(("scenario_code", scenario.scenario_code))
    inputs.append(("driver_profile", scenario.driver_profile or "standard"))
    inputs.append(("vehicle_type", scenario.vehicle_type or "sedan"))
    inputs.append(("limits", scenario.limits or "standard"))
    inputs.append(("discounts", scenario.discounts or "none"))
    inputs.append(("tier", scenario.tier or "T1"))
    inputs.append(("engine", engine["name"]))
    inputs.append(("engine_version", engine["version"]))
    inputs.append(("config_version", cfg.version))
    inputs.append(("label", label))

    traces.append({"step": step, "name": "Base Premium", "factor": "base_premium",
                   "value": cfg.base_premium, "running": premium,
                   "note": f"Starting base — {label}"})
    step += 1

    driver = (scenario.driver_profile or "").lower()
    if "young" in driver:
        factor = cfg.age_factor_young
        premium *= factor
        traces.append({"step": step, "name": "Young Driver Factor", "factor": "age_factor_young",
                       "value": factor, "running": premium, "note": f"{label} — age < 25"})
        step += 1
    elif "experienced" in driver:
        factor = cfg.age_factor_experienced
        premium *= factor
        traces.append({"step": step, "name": "Experienced Driver Factor", "factor": "age_factor_experienced",
                       "value": factor, "running": premium, "note": f"{label} — age > 10 years"})
        step += 1

    vehicle = (scenario.vehicle_type or "").lower()
    if "suv" in vehicle:
        factor = cfg.suv_factor
        premium *= factor
        traces.append({"step": step, "name": "SUV Factor", "factor": "suv_factor",
                       "value": factor, "running": premium,
                       "note": f"{label} — SUV vehicle class"})
        step += 1

    limits = (scenario.limits or "").lower()
    if "higher" in limits or "250" in limits or "300" in limits:
        factor = cfg.higher_limits_factor
        premium *= factor
        traces.append({"step": step, "name": "Higher Limits Factor", "factor": "higher_limits_factor",
                       "value": factor, "running": premium,
                       "note": f"{label} — higher liability limits"})
        step += 1

    discounts = (scenario.discounts or "").lower()
    if "home" in discounts:
        factor = cfg.home_discount
        premium *= factor
        traces.append({"step": step, "name": "Home Discount", "factor": "home_discount",
                       "value": factor, "running": premium,
                       "note": f"{label} — home policy bundling discount"})
        step += 1

    outputs.append(("final_premium", round(premium, 2)))
    outputs.append(("engine_mode", engine_mode))
    outputs.append(("label", f"{label} — local synthetic rating output"))

    return premium, traces, inputs, outputs
