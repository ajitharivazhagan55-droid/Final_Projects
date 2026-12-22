from io import BytesIO

import fitz
from fitz import Rect

from app.extensions import db
from app.models.survey import (
    AuditEvent,
    HistoricalPremium,
    HistoricalSurvey,
    Scenario,
)
from tests.conftest import login


def _pdf_with_text(text):
    document = fitz.open()
    page = document.new_page()
    page.insert_textbox(Rect(48, 48, 550, 790), text, fontsize=8)
    data = document.tobytes()
    document.close()
    return data


def _synthetic_pdf():
    lines = [
        "S01: clean driver; Driver profile: clean; Vehicle year: 2025; Vehicle type: sedan; Limits: standard; Deductible: 500; Discounts: none; Tier: T1.",
        "S02: young driver; Driver profile: young; Vehicle year: 2024; Vehicle type: SUV; Limits: higher; Deductible: 1000; Discounts: none; Tier: T2.",
        "S03: experienced driver; Driver profile: experienced; Vehicle year: 2023; Vehicle type: sedan; Limits: standard; Deductible: 500; Tier: T1.",
        "S04: tier mismatch; Driver profile: clean; Vehicle year: 2022; Vehicle type: sedan; Limits: standard; Deductible: 500; Discounts: none; Tier: T3.",
        "S05: missing input; Driver profile: clean; Vehicle year: 2021; Vehicle type: sedan; Limits: standard; Discounts: none; Tier: T1.",
        "S06: ambiguous instruction; Driver profile: experienced; Vehicle year: 2020; Vehicle type: sedan; Limits: ambiguous 100/300 or 250/500; Deductible: 500; Discounts: none; Tier: T1.",
        "Survey limit instruction: use 100/300.",
        "Survey limit instruction: use 250/500.",
    ]
    return _pdf_with_text("\n".join(lines))


def test_synthetic_upload_to_review_workflow(app, client):
    login(client, "analyst")
    response = client.post(
        "/api/uploads",
        data={"file": (BytesIO(_synthetic_pdf()), "synthetic-survey.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    upload_id = response.json["upload"]["id"]

    extracted = client.post(f"/api/uploads/{upload_id}/extract")
    assert extracted.status_code == 200
    assert extracted.json["extraction"][0]["scenarios"] == 6
    assert extracted.json["extraction"][0]["conflicts"] == 1
    assert client.post(f"/api/uploads/{upload_id}/extract").status_code == 409

    scenarios = client.get(f"/api/scenarios?upload_id={upload_id}").json["scenarios"]
    assert [scenario["scenario_code"] for scenario in scenarios] == [
        "S01", "S02", "S03", "S04", "S05", "S06"
    ]
    assert all(
        mapping["source_instruction_id"] is not None
        for scenario in scenarios
        for mapping in client.get(f"/api/scenarios/{scenario['id']}").json["mappings"]
    )
    for scenario in scenarios:
        details = client.get(f"/api/scenarios/{scenario['id']}").json
        for mapping in details["mappings"]:
            confirmed = client.patch(
                f"/api/mappings/{mapping['id']}",
                json={"verification_status": "Verified"},
            )
            assert confirmed.status_code == 200

    with app.app_context():
        history = HistoricalSurvey(
            survey_version="MIR-DOI-Survey-2026.01",
            effective_date="2026-01-01",
            template_version="1",
        )
        history.premiums.append(HistoricalPremium(
            scenario_code="S02",
            prior_premium=1000,
            factor_version="MIR-Factors-2026.01",
            change_note="Synthetic prior factor set for movement review",
            input_snapshot=(
                '{"inputs":{"driver_profile":"young","vehicle_type":"sedan",'
                '"limits":"standard"},"rating_factors":{"base_premium":1000}}'
            ),
        ))
        db.session.add(history)
        db.session.commit()

    scenario_ids = {scenario["scenario_code"]: scenario["id"] for scenario in scenarios}
    s04 = client.get(f"/api/scenarios/{scenario_ids['S04']}").json["scenario"]
    assert s04["driver_profile"] == "clean"
    assert s04["tier"] == "T3"
    blocked_rate = client.post(f"/api/scenarios/{scenario_ids['S05']}/rate")
    assert blocked_rate.status_code == 422
    assert blocked_rate.json["exceptions"][0]["rule_id"] == "VR01"

    for code in ("S01", "S02"):
        assert client.post(f"/api/scenarios/{scenario_ids[code]}/rate").status_code == 200
    s03_rate = client.post(f"/api/scenarios/{scenario_ids['S03']}/rate")
    assert s03_rate.status_code == 200
    s03_exceptions = client.get(
        f"/api/scenarios/{scenario_ids['S03']}"
    ).json["exceptions"]
    assert any(item["rule_id"] == "VR04" for item in s03_exceptions)
    blocked_tier_rate = client.post(f"/api/scenarios/{scenario_ids['S04']}/rate")
    assert blocked_tier_rate.status_code == 422
    s04_exceptions = client.get(
        f"/api/scenarios/{scenario_ids['S04']}"
    ).json["exceptions"]
    assert any(item["rule_id"] == "VR03" for item in s04_exceptions)
    movement_findings = client.get(
        f"/api/scenarios/{scenario_ids['S02']}"
    ).json["exceptions"]
    assert any(item["rule_id"] == "AN01" for item in movement_findings)
    ambiguous = client.post(f"/api/scenarios/{scenario_ids['S06']}/validate")
    assert any(item["rule_id"] == "VR02" for item in ambiguous.json["findings"])

    template = client.post(f"/api/templates/{upload_id}/generate")
    assert template.status_code == 201
    template_id = template.json["template"]["id"]
    assert template.json["synthetic_data"] is True
    assert len(template.json["values"]) == 78
    assert client.post(
        f"/api/templates/{template_id}/submit-for-review"
    ).status_code == 200

    login(client, "reviewer")
    blocked_approval = client.post(
        f"/api/templates/{template_id}/approve",
        json={"comment": "Reviewing synthetic template"},
    )
    assert blocked_approval.status_code == 422
    rejected = client.post(
        f"/api/templates/{template_id}/reject",
        json={"comment": "Return for missing inputs and tier correction"},
    )
    assert rejected.status_code == 200

    login(client, "analyst")
    for code, field_name, value in (
        ("S04", "tier", "T1"),
        ("S05", "deductible", "500"),
        ("S06", "limits", "higher"),
    ):
        details = client.get(f"/api/scenarios/{scenario_ids[code]}").json
        mapping = next(item for item in details["mappings"] if item["field_name"] == field_name)
        updated = client.patch(
            f"/api/mappings/{mapping['id']}",
            json={"mapped_value": value, "verification_status": "Verified"},
        )
        assert updated.status_code == 200
    assert client.get(f"/api/scenarios/{scenario_ids['S05']}").json["scenario"]["deductible"] == "500"

    login(client, "reviewer")
    for code in ("S04", "S05", "S06"):
        scenario = client.get(f"/api/scenarios/{scenario_ids[code]}").json
        for exception in scenario["exceptions"]:
            if exception["is_blocking"] and exception["status"] == "Open":
                resolved = client.post(
                    f"/api/scenarios/{scenario_ids[code]}/exceptions/{exception['id']}/resolve",
                    json={"comment": "Resolved for synthetic demonstration"},
                )
                assert resolved.status_code == 200

    login(client, "analyst")
    for code in ("S01", "S02", "S03", "S04", "S05", "S06"):
        rated = client.post(f"/api/scenarios/{scenario_ids[code]}/rate")
        assert rated.status_code == 200, rated.json
        assert rated.json["rating_run"]["engine_mode"] == "SIMULATED_RATING_ENGINE"

    comparison = client.get(
        f"/api/historical/comparisons?upload_id={upload_id}"
    ).json["comparisons"]
    s02_comparison = next(item for item in comparison if item["scenario_code"] == "S02")
    assert s02_comparison["change_percent"] is not None
    assert s02_comparison["historical"]["input_snapshot"]["inputs"]["vehicle_type"] == "sedan"
    assert s02_comparison["current_scenario"]["vehicle_type"] == "SUV"
    assert s02_comparison["calculation_trace"]

    final_template = client.post(f"/api/templates/{upload_id}/generate")
    assert final_template.status_code == 201
    template_id = final_template.json["template"]["id"]
    assert final_template.json["template"]["version"] == "2"
    assert client.post(
        f"/api/templates/{template_id}/submit-for-review"
    ).status_code == 200
    login(client, "reviewer")
    approved = client.post(
        f"/api/templates/{template_id}/approve",
        json={"comment": "Evidence and exceptions reviewed"},
    )
    assert approved.status_code == 200, approved.json
    assert approved.json["template"]["status"] == "Approved"
    final_report = client.get(f"/api/templates/{template_id}/report")
    assert final_report.status_code == 200
    assert final_report.mimetype == "application/pdf"
    assert final_report.data.startswith(b"%PDF-")

    audit = client.get(f"/api/audit?upload_id={upload_id}")
    assert audit.status_code == 200
    assert any(item["action"] == "approved" for item in audit.json["events"])
    assert any(item["action"] == "final_report_generated" for item in audit.json["events"])
    replay = audit.json["replay"]
    assert replay["upload"]["id"] == upload_id
    assert replay["documents"][0]["source_instructions"]
    assert replay["requirements"]
    s01_replay = next(
        item for item in replay["scenarios"]
        if item["scenario"]["scenario_code"] == "S01"
    )
    assert s01_replay["mappings"][0]["source"]["page_number"] is not None
    assert s01_replay["rating_runs"][0]["inputs"]
    assert s01_replay["rating_runs"][0]["configuration"]["engine_name"]
    assert s01_replay["rating_runs"][0]["calculation_trace"]
    assert replay["historical_records"]
    approved_replay = next(
        item for item in replay["templates"]
        if item["template"]["id"] == template_id
    )
    assert approved_replay["values"]
    assert approved_replay["approval"]["decision"] == "Approved"

    with app.app_context():
        assert AuditEvent.query.count() > 0


def test_unrecognized_document_does_not_invent_scenarios(client):
    login(client, "analyst")
    response = client.post(
        "/api/uploads",
        data={"file": (BytesIO(_pdf_with_text("This document has no scenario data.")), "other.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    upload_id = response.json["upload"]["id"]

    extracted = client.post(f"/api/uploads/{upload_id}/extract")
    assert extracted.status_code == 200
    assert extracted.json["extraction"][0]["scenarios"] == 0


def test_upload_rejects_mismatched_file_content(client):
    login(client, "analyst")
    response = client.post(
        "/api/uploads",
        data={"file": (BytesIO(b"not a PDF"), "fake.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert response.json["error"] == "File content does not match PDF format"


def test_role_enforcement_and_health(client):
    assert client.get("/api/uploads").status_code == 401
    assert client.get("/api/health").json["status"] == "ok"

    login(client, "reviewer")
    response = client.post(
        "/api/uploads",
        data={"file": (BytesIO(_synthetic_pdf()), "reviewer-upload.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 403


def test_no_filing_or_rating_plan_mutation_routes(app):
    routes = {rule.rule.lower() for rule in app.url_map.iter_rules()}
    assert not any(
        "doi" in route or "rating-plan" in route
        for route in routes
    )


def test_approval_rechecks_required_inputs_even_without_open_exceptions(app, client):
    login(client, "analyst")
    response = client.post(
        "/api/uploads",
        data={"file": (BytesIO(_pdf_with_text(
            "S01: clean driver; Driver profile: clean; Vehicle year: 2025; "
            "Vehicle type: sedan; Limits: standard; Deductible: 500; "
            "Discounts: none; Tier: T1."
        )), "single-scenario.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    upload_id = response.json["upload"]["id"]
    assert client.post(f"/api/uploads/{upload_id}/extract").status_code == 200
    scenario = client.get(f"/api/scenarios?upload_id={upload_id}").json["scenarios"][0]
    details = client.get(f"/api/scenarios/{scenario['id']}").json
    for mapping in details["mappings"]:
        assert client.patch(
            f"/api/mappings/{mapping['id']}",
            json={"verification_status": "Verified"},
        ).status_code == 200

    with app.app_context():
        scenario_record = db.session.get(Scenario, scenario["id"])
        scenario_record.deductible = None
        db.session.commit()

    template = client.post(f"/api/templates/{upload_id}/generate")
    template_id = template.json["template"]["id"]
    assert client.post(f"/api/templates/{template_id}/submit-for-review").status_code == 200
    login(client, "reviewer")
    approval = client.post(
        f"/api/templates/{template_id}/approve",
        json={"comment": "Reviewing required input completeness"},
    )
    assert approval.status_code == 422
    assert any("deductible" in blocker for blocker in approval.json["blockers"])


def test_pending_template_can_be_returned_for_mapping_corrections(client):
    login(client, "analyst")
    response = client.post(
        "/api/uploads",
        data={"file": (BytesIO(_pdf_with_text(
            "S01: clean driver; Driver profile: clean; Vehicle year: 2025; "
            "Vehicle type: sedan; Limits: standard; Deductible: 500; "
            "Discounts: none; Tier: T1."
        )), "correction-workflow.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    upload_id = response.json["upload"]["id"]
    assert client.post(f"/api/uploads/{upload_id}/extract").status_code == 200
    scenario = client.get(f"/api/scenarios?upload_id={upload_id}").json["scenarios"][0]
    details = client.get(f"/api/scenarios/{scenario['id']}").json
    mapping = next(
        item for item in details["mappings"]
        if item["source_instruction_id"] is not None
    )

    template = client.post(f"/api/templates/{upload_id}/generate")
    template_id = template.json["template"]["id"]
    assert client.post(
        f"/api/templates/{template_id}/submit-for-review"
    ).status_code == 200
    frozen = client.patch(
        f"/api/mappings/{mapping['id']}",
        json={"verification_status": "Verified"},
    )
    assert frozen.status_code == 409

    login(client, "reviewer")
    returned = client.post(
        f"/api/templates/{template_id}/return-for-corrections",
        json={"reason": "Confirm source evidence before resubmitting"},
    )
    assert returned.status_code == 200
    assert returned.json["template"]["status"] == "Correction Requested"

    login(client, "analyst")
    correction_detail = client.get(f"/api/templates/{template_id}")
    assert correction_detail.json["template"]["correction_comment"] == (
        "Confirm source evidence before resubmitting"
    )
    confirmed = client.patch(
        f"/api/mappings/{mapping['id']}",
        json={"verification_status": "Verified"},
    )
    assert confirmed.status_code == 200
    revision = client.post(f"/api/templates/{upload_id}/generate")
    assert revision.status_code == 201
    assert revision.json["template"]["version"] == "2"
