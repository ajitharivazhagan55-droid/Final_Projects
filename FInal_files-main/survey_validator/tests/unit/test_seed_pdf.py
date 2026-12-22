from seed_data import _create_demo_pdf
from app.extraction.deterministic import extract_scenarios, find_conflicting_instructions
from app.extraction.parsers import parse_pdf


def test_formatted_seed_pdf_keeps_scenarios_and_review_cases_extractable(tmp_path):
    pdf_path = tmp_path / "synthetic-survey.pdf"
    pdf_path.write_bytes(_create_demo_pdf())

    pages = parse_pdf(pdf_path)
    scenarios = extract_scenarios(pages)
    conflicts = find_conflicting_instructions(pages)

    assert len(pages) == 8
    assert [scenario["scenario_code"] for scenario in scenarios] == [
        f"S{number:02}" for number in range(1, 7)
    ]
    assert scenarios[2]["discounts"] is None
    assert scenarios[4]["deductible"] is None
    assert len(conflicts) == 1
    assert conflicts[0]["field"] == "limit"
