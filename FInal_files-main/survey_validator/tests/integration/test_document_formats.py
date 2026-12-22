from io import BytesIO

import fitz
from docx import Document as WordDocument
from fitz import Rect
from openpyxl import Workbook

from seed_data import (
    SYNTHETIC_COMPANIES,
    _create_demo_company_reports,
    _create_demo_office_samples,
    _create_demo_scenario_pdfs,
)
from tests.conftest import login


SCENARIO = (
    "S01: clean driver; Driver profile: clean; Vehicle year: 2025; "
    "Vehicle type: sedan; Limits: standard; Deductible: 500; "
    "Discounts: none; Tier: T1."
)


def _upload_and_extract(client, filename, content):
    response = client.post(
        "/api/uploads",
        data={"file": (BytesIO(content), filename)},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201, response.json
    upload_id = response.json["upload"]["id"]
    extracted = client.post(f"/api/uploads/{upload_id}/extract")
    assert extracted.status_code == 200, extracted.json
    return client.get(f"/api/scenarios?upload_id={upload_id}").json["scenarios"]


def test_docx_and_xlsx_uploads_keep_source_locations(client):
    login(client, "analyst")

    word = WordDocument()
    word.add_paragraph(SCENARIO)
    table = word.add_table(rows=1, cols=8)
    headers = [
        "Scenario code", "Driver profile", "Vehicle year", "Vehicle type",
        "Coverage limits", "Deductible", "Discounts", "Rating tier",
    ]
    for cell, header in zip(table.rows[0].cells, headers):
        cell.text = header
    values = ["S02: young driver", "young", "2024", "SUV", "higher", "1000", "none", "T2"]
    for cell, value in zip(table.add_row().cells, values):
        cell.text = value
    word_bytes = BytesIO()
    word.save(word_bytes)
    word_scenarios = _upload_and_extract(client, "synthetic-instructions.docx", word_bytes.getvalue())
    assert {item["scenario_code"] for item in word_scenarios} == {"S01", "S02"}
    table_scenario = next(item for item in word_scenarios if item["scenario_code"] == "S02")
    word_details = client.get(f"/api/scenarios/{table_scenario['id']}").json
    word_mappings = {item["field_name"]: item for item in word_details["mappings"]}
    assert word_mappings["vehicle_year"]["mapped_value"] == "2024"
    assert word_mappings["vehicle_year"]["source"]["section_ref"] == "Table 1, row 2"
    assert "Vehicle year: 2024" in word_mappings["vehicle_year"]["source_text"]

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Rating Scenarios"
    worksheet.append(headers)
    worksheet.append(["S01: clean driver", "clean", 2025, "sedan", "standard", 500, "none", "T1"])
    worksheet.append(["S02: young driver", "young", 2024, "SUV", "higher", 1000, "none", "T2"])
    spreadsheet_bytes = BytesIO()
    workbook.save(spreadsheet_bytes)
    xlsx_scenarios = _upload_and_extract(
        client, "synthetic-instructions.xlsx", spreadsheet_bytes.getvalue()
    )
    assert {item["scenario_code"] for item in xlsx_scenarios} == {"S01", "S02"}
    spreadsheet_scenario = next(
        item for item in xlsx_scenarios if item["scenario_code"] == "S02"
    )
    xlsx_details = client.get(f"/api/scenarios/{spreadsheet_scenario['id']}").json
    xlsx_mappings = {item["field_name"]: item for item in xlsx_details["mappings"]}
    assert xlsx_mappings["vehicle_year"]["mapped_value"] == "2024"
    assert xlsx_mappings["vehicle_year"]["source"]["section_ref"] == (
        "Rating Scenarios, row 3"
    )
    assert "Vehicle year: 2024" in xlsx_mappings["vehicle_year"]["source_text"]


def test_synthetic_office_samples_upload_all_six_scenarios(client, tmp_path):
    login(client, "analyst")

    for sample_path in _create_demo_office_samples(tmp_path):
        response = client.post(
            "/api/uploads",
            data={"file": (BytesIO(sample_path.read_bytes()), sample_path.name)},
            content_type="multipart/form-data",
        )
        assert response.status_code == 201, response.json
        upload_id = response.json["upload"]["id"]
        extracted = client.post(f"/api/uploads/{upload_id}/extract")
        assert extracted.status_code == 200, extracted.json

        scenarios = client.get(f"/api/scenarios?upload_id={upload_id}").json["scenarios"]
        by_code = {item["scenario_code"]: item for item in scenarios}
        assert set(by_code) == {f"S{index:02d}" for index in range(1, 7)}
        assert by_code["S03"]["discounts"] is None
        assert by_code["S04"]["tier"] == "T3"
        assert by_code["S05"]["deductible"] is None
        assert "ambiguous" in by_code["S06"]["limits"].lower()

        audit = client.get(f"/api/audit?upload_id={upload_id}")
        assert audit.status_code == 200, audit.json
        conflict = next(
            item for item in audit.json["replay"]["exceptions"]
            if item["exception_type"] == "Conflicting instructions"
        )
        expected_location = (
            "Paragraph " if sample_path.suffix == ".docx" else "Instructions, row "
        )
        assert expected_location in conflict["observed_value"]


def test_individual_scenario_pdfs_upload_as_separate_scenarios(client, tmp_path):
    login(client, "analyst")

    sample_paths = _create_demo_scenario_pdfs(tmp_path)
    assert len(sample_paths) == 6

    for index, sample_path in enumerate(sample_paths, start=1):
        with fitz.open(sample_path) as document:
            report_text = "\n".join(page.get_text() for page in document)
            assert "Synthetic Survey Instructions" in report_text
            assert "State: Miranova" in report_text
            assert "Line of business: Private Passenger Auto" in report_text
            assert "Data classification: Synthetic only" in report_text
            assert "PREMIUM SURVEY AI VALIDATOR" not in report_text
            assert document.page_count == (2 if index == 6 else 1)

        response = client.post(
            "/api/uploads",
            data={"file": (BytesIO(sample_path.read_bytes()), sample_path.name)},
            content_type="multipart/form-data",
        )
        assert response.status_code == 201, response.json
        upload_id = response.json["upload"]["id"]
        extracted = client.post(f"/api/uploads/{upload_id}/extract")
        assert extracted.status_code == 200, extracted.json

        scenarios = client.get(
            f"/api/scenarios?upload_id={upload_id}"
        ).json["scenarios"]
        expected_code = f"S{index:02d}"
        assert [item["scenario_code"] for item in scenarios] == [expected_code]
        scenario = scenarios[0]
        if expected_code == "S03":
            assert scenario["discounts"] is None
        elif expected_code == "S05":
            assert scenario["deductible"] is None
        elif expected_code == "S06":
            assert "ambiguous" in scenario["limits"].lower()
            audit = client.get(f"/api/audit?upload_id={upload_id}")
            assert audit.status_code == 200, audit.json
            assert any(
                item["exception_type"] == "Conflicting instructions"
                for item in audit.json["replay"]["exceptions"]
            )


def test_fictional_company_reports_upload_all_scenarios(client, tmp_path):
    login(client, "analyst")

    sample_paths = _create_demo_company_reports(tmp_path)
    assert len(sample_paths) == len(SYNTHETIC_COMPANIES) == 4

    for sample_path, (company_name, report_code) in zip(
        sample_paths, SYNTHETIC_COMPANIES
    ):
        with fitz.open(sample_path) as document:
            report_text = "\n".join(page.get_text() for page in document)
            assert document.page_count == 3
            assert company_name in report_text
            assert f"DEMO-{report_code}-2027" in report_text
            assert "SYNTHETIC DEMO" in report_text
            assert "NOT A BILL OR PROOF OF COVERAGE" in report_text
            assert "no payment is due" in report_text.lower()
            assert "\ufffd" not in report_text
            assert "Survey limit instruction: use 100/300." in report_text
            assert "Survey limit instruction: use 250/500." in report_text
            assert "Liberty Mutual" not in report_text
            assert "USAA" not in report_text

        response = client.post(
            "/api/uploads",
            data={"file": (BytesIO(sample_path.read_bytes()), sample_path.name)},
            content_type="multipart/form-data",
        )
        assert response.status_code == 201, response.json
        upload_id = response.json["upload"]["id"]
        extracted = client.post(f"/api/uploads/{upload_id}/extract")
        assert extracted.status_code == 200, extracted.json

        scenarios = client.get(
            f"/api/scenarios?upload_id={upload_id}"
        ).json["scenarios"]
        by_code = {item["scenario_code"]: item for item in scenarios}
        assert set(by_code) == {f"S{index:02d}" for index in range(1, 7)}
        assert by_code["S05"]["deductible"] is None
        assert "ambiguous" in by_code["S06"]["limits"].lower()

        audit = client.get(f"/api/audit?upload_id={upload_id}")
        assert audit.status_code == 200, audit.json
        assert any(
            item["exception_type"] == "Conflicting instructions"
            for item in audit.json["replay"]["exceptions"]
        )


def test_invalid_effective_date_and_out_of_range_vehicle_are_flagged(client):
    login(client, "analyst")
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_textbox(
        Rect(48, 48, 550, 790),
        SCENARIO.replace("2025", "1900"),
        fontsize=10,
    )
    content = pdf.tobytes()
    pdf.close()

    invalid_date = client.post(
        "/api/uploads",
        data={
            "effective_date": "2027-13-40",
            "file": (BytesIO(content), "invalid-date.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert invalid_date.status_code == 400

    scenarios = _upload_and_extract(client, "out-of-range.pdf", content)
    checked = client.post(f"/api/scenarios/{scenarios[0]['id']}/validate")
    assert any(item["rule_id"] == "VR07" for item in checked.json["findings"])
