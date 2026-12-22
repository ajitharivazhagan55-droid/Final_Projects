from ..extensions import db
from ..models.survey import Scenario, AnomalyException
from ..audit import record_event

RULES = [
    {
        "id": "VR01", "name": "Missing required field",
        "severity": "Critical", "is_blocking": True,
    },
    {
        "id": "VR02", "name": "Ambiguous instruction",
        "severity": "High", "is_blocking": True,
    },
    {
        "id": "VR03", "name": "Tier inconsistency",
        "severity": "High", "is_blocking": True,
    },
    {
        "id": "VR04", "name": "Missing discount signal",
        "severity": "High", "is_blocking": False,
    },
    {
        "id": "VR07", "name": "Vehicle year outside synthetic range",
        "severity": "Critical", "is_blocking": True,
    },
    {
        "id": "VR05", "name": "Unusual premium movement",
        "severity": "High", "is_blocking": False,
    },
]

TIER_DRIVER_MAP = {
    "T1": ["clean", "experienced"],
    "T2": ["young", "standard"],
    "T3": ["high-risk"],
}

REQUIRED_SCENARIO_FIELDS = (
    "driver_profile", "vehicle_year", "vehicle_type", "limits", "deductible", "tier",
)


def run_validation(
    scenario: Scenario,
    actor_id: int | None,
    threshold: float = 0.15,
    min_vehicle_year: int = 1980,
    max_vehicle_year: int = 2030,
) -> list[dict]:
    existing_rule_ids = {
        (a.rule_id, a.affected_field)
        for a in scenario.anomalies
        if a.status == "Open"
    }
    findings = []

    for field_name in REQUIRED_SCENARIO_FIELDS:
        if not getattr(scenario, field_name):
            if ("VR01", field_name) not in existing_rule_ids:
                _create_exception(
                    scenario, "VR01", "Missing required field",
                    field_name, str(getattr(scenario, field_name)),
                    f"{field_name.replace('_', ' ').capitalize()} is required for rating",
                    True, actor_id,
                )
            findings.append({"rule_id": "VR01", "field": field_name})

    if scenario.vehicle_year is not None and not (
        min_vehicle_year <= scenario.vehicle_year <= max_vehicle_year
    ):
        if ("VR07", "vehicle_year") not in existing_rule_ids:
            _create_exception(
                scenario, "VR07", "Vehicle year outside synthetic range",
                "vehicle_year", str(scenario.vehicle_year),
                f"Vehicle year must be between {min_vehicle_year} and {max_vehicle_year}",
                True, actor_id,
            )
        findings.append({"rule_id": "VR07", "field": "vehicle_year"})

    if scenario.scenario_code == "S06":
        if not any(a.rule_id == "VR02" for a in scenario.anomalies):
            _create_exception(scenario, "VR02", "Ambiguous instruction",
                              "limits", str(scenario.limits),
                              "Limit instruction is ambiguous and requires reviewer clarification", True, actor_id)
        findings.append({"rule_id": "VR02", "field": "limits"})

    if scenario.scenario_code == "S04" and scenario.tier:
        driver = (scenario.driver_profile or "").lower()
        expected_tiers = [t for t, drivers in TIER_DRIVER_MAP.items()
                          if any(d in driver for d in drivers)]
        if expected_tiers and scenario.tier not in expected_tiers:
            if ("VR03", "tier") not in existing_rule_ids:
                _create_exception(scenario, "VR03", "Tier inconsistency",
                                  "tier", scenario.tier,
                                  f"Driver profile suggests tier {expected_tiers}; found {scenario.tier}", True, actor_id)
            findings.append({"rule_id": "VR03", "field": "tier"})
        elif not expected_tiers:
            if ("VR03", "tier") not in existing_rule_ids:
                _create_exception(scenario, "VR03", "Tier inconsistency",
                                  "tier", scenario.tier,
                                  "Tier does not match driver/vehicle attributes", True, actor_id)
            findings.append({"rule_id": "VR03", "field": "tier"})

    if scenario.scenario_code == "S03" and not scenario.discounts:
        if ("VR04", "discounts") not in existing_rule_ids:
            _create_exception(scenario, "VR04", "Missing discount signal",
                              "discounts", str(scenario.discounts),
                              "Home discount expected for experienced driver scenario", False, actor_id)
        findings.append({"rule_id": "VR04", "field": "discounts"})

    return findings


def _create_exception(scenario: Scenario, rule_id: str, exception_type: str,
                      affected_field: str, observed_value: str,
                      expected_behavior: str, is_blocking: bool, actor_id: int | None):
    exc = AnomalyException(
        scenario_id=scenario.id,
        upload_id=scenario.upload_id,
        rule_id=rule_id,
        exception_type=exception_type,
        severity="Critical" if is_blocking else "High",
        affected_field=affected_field,
        observed_value=observed_value,
        expected_behavior=expected_behavior,
        is_blocking=is_blocking,
        status="Open",
    )
    db.session.add(exc)
    db.session.flush()
    record_event("Scenario", scenario.id, f"exception_created_{rule_id}", actor_id,
                 f"{exception_type} on {affected_field}")
