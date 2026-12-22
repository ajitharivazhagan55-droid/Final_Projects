import json
from getpass import getpass
from pathlib import Path

import fitz
from docx import Document as WordDocument
from docx.enum.section import WD_ORIENT
from docx.shared import Pt
from fitz import Point, Rect
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app import create_app
from app.anomaly.detector import run_anomaly_checks
from app.audit import record_event
from app.config import Config
from app.extensions import db
from app.extraction.service import extract_from_document
from app.models.survey import (
    Document,
    HistoricalPremium,
    HistoricalSurvey,
    Scenario,
    SurveyUpload,
)
from app.models.user import Role, User
from app.rating.engine import run_rating
from app.schema import upgrade_local_schema
from app.validation.rules import run_validation

SURVEY_VERSION = "MIR-DOI-Survey-2027.01"
DEMO_ACCOUNTS = (
    ("analyst", "analyst@example.test", "Analyst"),
    ("reviewer", "reviewer@example.test", "Reviewer"),
    ("admin", "admin@example.test", "Administrator"),
)

SCENARIO_TEXT = (
    "S01: Clean driver, 2025 sedan, standard limits\n"
    "Driver profile: clean\nVehicle year: 2025\nVehicle type: sedan\n"
    "Limits: standard\nDeductible: 500\nDiscounts: none\nTier: T1",
    "S02: Young driver, 2024 SUV, higher limits\n"
    "Driver profile: young\nVehicle year: 2024\nVehicle type: SUV\n"
    "Limits: higher\nDeductible: 1000\nDiscounts: none\nTier: T2",
    "S03: Experienced driver, home discount\n"
    "Driver profile: experienced\nVehicle year: 2023\nVehicle type: sedan\n"
    "Limits: standard\nDeductible: 500\n"
    "Review note: Home discount is expected, but the discount input is omitted.\n"
    "Tier: T1",
    "S04: One-way tier mismatch\n"
    "Driver profile: clean\nVehicle year: 2022\nVehicle type: sedan\n"
    "Limits: standard\nDeductible: 500\nDiscounts: none\nTier: T3",
    "S05: Missing deductible input\n"
    "Driver profile: clean\nVehicle year: 2021\nVehicle type: sedan\n"
    "Limits: standard\nReview note: Deductible input is intentionally omitted.\n"
    "Discounts: none\nTier: T1",
    "S06: Ambiguous limit instruction\n"
    "Driver profile: experienced\nVehicle year: 2020\nVehicle type: sedan\n"
    "Limits: ambiguous 100/300 or 250/500\nDeductible: 500\n"
    "Discounts: none\nTier: T1",
)
OFFICE_SCENARIO_HEADERS = [
    "Scenario Code",
    "Driver Profile",
    "Vehicle Year",
    "Vehicle Type",
    "Limits",
    "Deductible",
    "Discounts",
    "Tier",
]
OFFICE_SCENARIO_ROWS = [
    ["S01: Clean driver, 2025 sedan, standard limits", "clean", 2025, "sedan", "standard", 500, "none", "T1"],
    ["S02: Young driver, 2024 SUV, higher limits", "young", 2024, "SUV", "higher", 1000, "none", "T2"],
    ["S03: Experienced driver, home discount expected", "experienced", 2023, "sedan", "standard", 500, None, "T1"],
    ["S04: One-way tier mismatch", "clean", 2022, "sedan", "standard", 500, "none", "T3"],
    ["S05: Missing deductible input", "clean", 2021, "sedan", "standard", None, "none", "T1"],
    ["S06: Ambiguous limit instruction", "experienced", 2020, "sedan", "ambiguous: 100/300 or 250/500", 500, "none", "T1"],
]
SCENARIO_TAGS = (
    "BASELINE",
    "PREMIUM MOVEMENT",
    "MISSING DISCOUNT",
    "TIER MISMATCH",
    "MISSING INPUT",
    "AMBIGUOUS LIMIT",
)
SCENARIO_REVIEW_NOTES = (
    "Reference scenario for validating a baseline simulated rating.",
    "Review unusual premium movement against factors and historical context.",
    "Home discount is expected but intentionally absent from the input.",
    "The submitted tier is intentionally inconsistent for reviewer review.",
    "Deductible is intentionally omitted to demonstrate completeness checks.",
    "Two different limit values require explicit human resolution.",
)
SYNTHETIC_COMPANIES = (
    ("Miranova Mutual Assurance", "MMA"),
    ("Greenhaven Assurance & Risk", "GAR"),
    ("Cedarvale Indemnity Company", "CIC"),
    ("Granite Isle Coverage", "GIC"),
)


def _create_demo_pdf() -> bytes:
    page_width, page_height = 612, 792
    navy = (0.09, 0.15, 0.25)
    teal = (0.04, 0.55, 0.53)
    ink = (0.13, 0.19, 0.28)
    muted = (0.39, 0.45, 0.53)
    pale = (0.95, 0.97, 0.98)
    line = (0.86, 0.89, 0.92)
    white = (1, 1, 1)

    document = fitz.open()
    document.set_metadata({
        "title": "Miranova Premium Survey Instruction Packet",
        "author": "Premium Survey AI Validator — Synthetic Demo",
        "subject": "Fictional private passenger auto survey scenarios",
    })

    cover = document.new_page(width=page_width, height=page_height)
    cover.draw_rect(Rect(0, 0, page_width, 188), color=navy, fill=navy)
    cover.insert_text(Point(48, 38), "MIRANOVA  /  SURVEY OPERATIONS", fontsize=10,
                      fontname="hebo", color=white)
    cover.draw_rect(Rect(48, 57, 198, 81), color=teal, fill=teal)
    cover.insert_text(Point(59, 73), "SYNTHETIC DATA ONLY", fontsize=8,
                      fontname="hebo", color=white)
    cover.insert_text(Point(48, 123), "Premium Survey", fontsize=27,
                      fontname="hebo", color=white)
    cover.insert_text(Point(48, 158), "Instruction Packet", fontsize=27,
                      fontname="hebo", color=white)
    cover.insert_text(Point(48, 177), "Review copy  •  Fictional data  •  Not for filing",
                      fontsize=9, fontname="helv", color=(0.82, 0.88, 0.93))

    cover.insert_text(Point(48, 225), "SURVEY DETAILS", fontsize=10,
                      fontname="hebo", color=teal)
    cover.draw_rect(Rect(48, 241, 564, 421), color=line, fill=pale)
    details = (
        ("State", "Miranova"),
        ("Line of business", "Private passenger auto"),
        ("Survey version", SURVEY_VERSION),
        ("Effective date", "01/01/2027"),
        ("Coverage", "Bodily injury and property damage"),
    )
    for index, (label, value) in enumerate(details):
        y = 273 + index * 34
        cover.insert_text(Point(66, y), label, fontsize=10, fontname="hebo", color=muted)
        cover.insert_text(Point(205, y), value, fontsize=10,
                          fontname="helv", color=ink)
        if index < len(details) - 1:
            cover.draw_line(Point(66, y + 12), Point(546, y + 12), color=line, width=0.6)

    cover.insert_text(Point(48, 466), "WHAT THIS PACKET DEMONSTRATES", fontsize=10,
                      fontname="hebo", color=teal)
    cover.insert_textbox(
        Rect(48, 481, 564, 545),
        "Six structured rating scenarios, traceable source text, intentional "
        "missing inputs, and one conflicting limit instruction for reviewer resolution.",
        fontsize=11, fontname="helv", color=ink, lineheight=1.35,
    )
    cover.draw_rect(Rect(48, 566, 564, 652), color=(0.98, 0.95, 0.88),
                    fill=(0.98, 0.95, 0.88))
    cover.insert_text(Point(64, 592), "PROTOTYPE SAFETY NOTICE", fontsize=9,
                      fontname="hebo", color=(0.55, 0.35, 0.08))
    cover.insert_textbox(
        Rect(64, 604, 548, 640),
        "All names, instructions, scenarios, and values are fictional. This document "
        "does not define real DOI requirements and must not be used for a real filing "
        "or customer rating.",
        fontsize=9, fontname="helv", color=ink, lineheight=1.25,
    )
    cover.insert_text(Point(48, 751), "PREMIUM SURVEY AI VALIDATOR  ·  01 / 08",
                      fontsize=8, fontname="helv", color=muted)

    for index, text in enumerate(SCENARIO_TEXT):
        page = document.new_page(width=page_width, height=page_height)
        first_line, *field_lines = text.splitlines()
        page.draw_rect(Rect(0, 0, page_width, 106), color=navy, fill=navy)
        page.insert_text(Point(48, 36), "MIRANOVA  /  PRIVATE PASSENGER AUTO",
                         fontsize=9, fontname="hebo", color=white)
        page.insert_text(Point(48, 58), "SURVEY SCENARIO", fontsize=8,
                         fontname="helv", color=(0.78, 0.85, 0.91))
        page.draw_rect(Rect(418, 25, 564, 49), color=teal, fill=teal)
        page.insert_text(Point(430, 41), SCENARIO_TAGS[index], fontsize=8,
                         fontname="hebo", color=white)

        page.insert_text(Point(48, 145), first_line, fontsize=19,
                         fontname="hebo", color=navy)
        page.insert_text(Point(48, 169), "Source fields", fontsize=10,
                         fontname="hebo", color=teal)
        page.insert_text(Point(48, 190),
                         "Values below are synthetic and shown as provided for review.",
                         fontsize=9, fontname="helv", color=muted)

        row_top = 216
        row_height = 42
        for field_index, field_line in enumerate(field_lines):
            y0 = row_top + field_index * row_height
            background = pale if field_index % 2 == 0 else white
            page.draw_rect(Rect(48, y0, 564, y0 + row_height - 2),
                           color=background, fill=background)
            page.insert_text(Point(64, y0 + 25), field_line, fontsize=10,
                             fontname="helv", color=ink)

        note_y = row_top + len(field_lines) * row_height + 27
        page.draw_rect(Rect(48, note_y - 19, 564, note_y + 44),
                       color=line, fill=(0.97, 0.98, 0.99))
        page.insert_text(Point(64, note_y), "REVIEW NOTE", fontsize=8,
                         fontname="hebo", color=teal)
        page.insert_textbox(
            Rect(64, note_y + 8, 548, note_y + 38),
            SCENARIO_REVIEW_NOTES[index], fontsize=9, fontname="helv", color=ink,
        )
        page.insert_text(Point(48, 751),
                         f"PREMIUM SURVEY AI VALIDATOR  ·  {index + 2:02d} / 08",
                         fontsize=8, fontname="helv", color=muted)

    conflict_page = document.new_page(width=page_width, height=page_height)
    conflict_page.draw_rect(Rect(0, 0, page_width, 106), color=navy, fill=navy)
    conflict_page.insert_text(Point(48, 38), "MIRANOVA  /  INSTRUCTION REVIEW",
                              fontsize=9, fontname="hebo", color=white)
    conflict_page.insert_text(Point(48, 76), "Conflicting limit statements",
                              fontsize=20, fontname="hebo", color=white)
    conflict_page.insert_text(Point(48, 151), "REVIEW REQUIRED", fontsize=9,
                              fontname="hebo", color=teal)
    conflict_page.insert_textbox(
        Rect(48, 169, 564, 224),
        "The packet contains two different limit instructions. Preserve both "
        "statements as evidence and have an authorized reviewer resolve the conflict.",
        fontsize=11, fontname="helv", color=ink, lineheight=1.3,
    )
    conflict_page.draw_rect(Rect(48, 244, 564, 296), color=line, fill=pale)
    conflict_page.insert_text(Point(64, 275),
                              "Survey limit instruction: use 100/300.",
                              fontsize=11, fontname="helv", color=ink)
    conflict_page.draw_rect(Rect(48, 309, 564, 361), color=line, fill=pale)
    conflict_page.insert_text(Point(64, 340),
                              "Survey limit instruction: use 250/500.",
                              fontsize=11, fontname="helv", color=ink)
    conflict_page.insert_textbox(
        Rect(48, 392, 564, 458),
        "These contradictory sample statements are synthetic and intentionally "
        "require review. Neither value should be guessed or treated as an approved rule.",
        fontsize=10, fontname="helv", color=muted, lineheight=1.3,
    )
    conflict_page.draw_rect(Rect(48, 501, 564, 572), color=(0.92, 0.97, 0.96),
                            fill=(0.92, 0.97, 0.96))
    conflict_page.insert_text(Point(64, 529), "HUMAN CONTROL", fontsize=9,
                              fontname="hebo", color=teal)
    conflict_page.insert_textbox(
        Rect(64, 539, 548, 562),
        "No rating plan or customer premium is changed by this prototype.",
        fontsize=9, fontname="helv", color=ink,
    )
    conflict_page.insert_text(Point(48, 751), "PREMIUM SURVEY AI VALIDATOR  ·  08 / 08",
                              fontsize=8, fontname="helv", color=muted)

    content = document.tobytes()
    document.close()
    return content


def _create_demo_scenario_pdfs(upload_folder: Path) -> list[Path]:
    upload_folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, text in enumerate(SCENARIO_TEXT):
        scenario_code = f"S{index + 1:02d}"
        document = fitz.open()
        document.set_metadata({
            "title": f"Miranova Synthetic Survey {scenario_code}",
            "author": "Premium Survey AI Validator - Synthetic Demo",
            "subject": f"Fictional private passenger auto scenario {scenario_code}",
        })
        page = document.new_page(width=612, height=792)
        first_line, *field_lines = text.splitlines()
        page.insert_text(
            Point(54, 60), "Synthetic Survey Instructions", fontsize=16,
            fontname="hebo", color=(0, 0, 0),
        )
        page.draw_line(Point(54, 75), Point(558, 75), color=(0, 0, 0), width=0.7)
        metadata = (
            "State: Miranova",
            "Line of business: Private Passenger Auto",
            f"Survey version: {SURVEY_VERSION}",
            "Effective date: 2027-01-01",
            "Data classification: Synthetic only; not an actual DOI instruction.",
        )
        for line_index, line in enumerate(metadata):
            page.insert_text(
                Point(54, 105 + line_index * 21), line, fontsize=10,
                fontname="helv", color=(0, 0, 0),
            )

        page.insert_text(
            Point(54, 235), first_line, fontsize=13,
            fontname="hebo", color=(0, 0, 0),
        )
        page.insert_text(
            Point(54, 262), "Scenario rating-input details", fontsize=11,
            fontname="hebo", color=(0, 0, 0),
        )

        for field_index, field_line in enumerate(field_lines):
            page.insert_text(
                Point(68, 290 + field_index * 25), field_line, fontsize=10,
                fontname="helv", color=(0, 0, 0),
            )

        page.insert_text(
            Point(54, 500), "Review note", fontsize=11,
            fontname="hebo", color=(0, 0, 0),
        )
        page.insert_textbox(
            Rect(54, 512, 558, 585), SCENARIO_REVIEW_NOTES[index],
            fontsize=10, fontname="helv", color=(0, 0, 0), lineheight=1.3,
        )
        page.insert_text(
            Point(54, 710),
            "All names, instructions, scenarios, and values are fictional.",
            fontsize=9, fontname="helv", color=(0, 0, 0),
        )
        page.insert_text(
            Point(500, 760), f"Page 1 of {2 if scenario_code == 'S06' else 1}",
            fontsize=9, fontname="helv", color=(0, 0, 0),
        )

        if scenario_code == "S06":
            conflict_page = document.new_page(width=612, height=792)
            conflict_page.insert_text(
                Point(54, 60), "Synthetic Survey Instructions (continued)",
                fontsize=16, fontname="hebo", color=(0, 0, 0),
            )
            conflict_page.insert_text(
                Point(54, 100), "Scenario: S06",
                fontsize=10, fontname="helv", color=(0, 0, 0),
            )
            conflict_page.draw_line(
                Point(54, 114), Point(558, 114), color=(0, 0, 0), width=0.7
            )
            conflict_page.insert_text(
                Point(54, 155), "Conflicting limit instructions",
                fontsize=12, fontname="hebo", color=(0, 0, 0),
            )
            conflict_page.insert_textbox(
                Rect(54, 174, 558, 230),
                "The instructions contain two different limit values. Preserve "
                "both statements and require an authorized reviewer to resolve "
                "the conflict. Neither value should be guessed.",
                fontsize=10, fontname="helv", color=(0, 0, 0), lineheight=1.3,
            )
            for statement, top in (
                ("Survey limit instruction: use 100/300.", 260),
                ("Survey limit instruction: use 250/500.", 292),
            ):
                conflict_page.insert_text(
                    Point(68, top), statement, fontsize=10,
                    fontname="helv", color=(0, 0, 0),
                )
            conflict_page.insert_text(
                Point(54, 710),
                "Both statements are synthetic; reviewer resolution is required.",
                fontsize=9, fontname="helv", color=(0, 0, 0),
            )
            conflict_page.insert_text(
                Point(500, 760), "Page 2 of 2",
                fontsize=9, fontname="helv", color=(0, 0, 0),
            )

        filename = f"miranova_synthetic_survey_2027_{scenario_code}.pdf"
        output_path = upload_folder / filename
        output_path.write_bytes(document.tobytes())
        document.close()
        paths.append(output_path)
    return paths


def _create_demo_company_reports(upload_folder: Path) -> list[Path]:
    upload_folder.mkdir(parents=True, exist_ok=True)
    paths = []
    scenario_summaries = (
        ("Baseline - clean driver", "$940.00", "$1,000.00", "+6.4%", "Rated"),
        ("Young driver - SUV", "$1,200.00", "$2,001.00", "+66.8%", "Movement review"),
        ("Experienced - home discount", "$970.00", "$900.00", "-7.2%", "Discount review"),
        ("Tier mismatch", "$1,180.00", "Not rated", "-", "Tier blocked"),
        ("Missing deductible", "$960.00", "Not rated", "-", "Input blocked"),
        ("Ambiguous limits", "$980.00", "Not rated", "-", "Limits blocked"),
    )

    def add_page_header(page, company_name: str, report_code: str, page_number: int):
        page.insert_text(
            Point(48, 48), company_name, fontsize=15,
            fontname="hebo", color=(0, 0, 0),
        )
        page.insert_text(
            Point(48, 68), "Private Passenger Auto - Miranova",
            fontsize=10, fontname="helv", color=(0, 0, 0),
        )
        page.draw_line(Point(48, 82), Point(564, 82), color=(0, 0, 0), width=0.7)
        page.insert_text(
            Point(48, 109), "Synthetic Premium Survey Report",
            fontsize=14, fontname="hebo", color=(0, 0, 0),
        )
        page.insert_text(
            Point(48, 130),
            "SYNTHETIC DEMO - FICTIONAL COMPANY - NOT A BILL OR PROOF OF COVERAGE",
            fontsize=8.5, fontname="hebo", color=(0, 0, 0),
        )
        page.insert_text(
            Point(48, 760),
            f"Reference: DEMO-{report_code}-2027  |  Page {page_number} of 3",
            fontsize=8, fontname="helv", color=(0, 0, 0),
        )

    for company_name, report_code in SYNTHETIC_COMPANIES:
        document = fitz.open()
        document.set_metadata({
            "title": f"Synthetic Premium Survey Report - {company_name}",
            "author": "Fictional synthetic data",
            "subject": "Synthetic private passenger auto premium summary",
        })

        summary_page = document.new_page(width=612, height=792)
        add_page_header(summary_page, company_name, report_code, 1)
        summary_page.insert_text(
            Point(48, 171), f"Report reference: DEMO-{report_code}-2027",
            fontsize=9, fontname="helv", color=(0, 0, 0),
        )
        summary_page.insert_text(
            Point(48, 190), "Account: Miranova Demonstration Account (fictional)",
            fontsize=9, fontname="helv", color=(0, 0, 0),
        )
        summary_page.insert_text(
            Point(48, 209), f"Survey version: {SURVEY_VERSION}",
            fontsize=9, fontname="helv", color=(0, 0, 0),
        )
        summary_page.insert_text(
            Point(48, 228), "Effective date: 2027-01-01  |  Currency: USD",
            fontsize=9, fontname="helv", color=(0, 0, 0),
        )
        summary_page.insert_text(
            Point(48, 263), "Scenario premium comparison (synthetic values)",
            fontsize=10, fontname="hebo", color=(0, 0, 0),
        )

        columns = (
            (48, "Scenario"),
            (202, "2026 prior"),
            (292, "2027 result"),
            (386, "Movement"),
            (462, "Review status"),
        )
        for x, label in columns:
            summary_page.insert_text(
                Point(x, 286), label, fontsize=8.2,
                fontname="hebo", color=(0, 0, 0),
            )
        summary_page.draw_line(
            Point(48, 292), Point(564, 292), color=(0, 0, 0), width=0.6
        )

        for row_index, values in enumerate(scenario_summaries):
            y = 313 + row_index * 31
            summary_page.insert_text(
                Point(48, y), values[0], fontsize=7.8,
                fontname="helv", color=(0, 0, 0),
            )
            for x, value in zip((202, 292, 386, 462), values[1:]):
                summary_page.insert_text(
                    Point(x, y), value, fontsize=7.8,
                    fontname="helv", color=(0, 0, 0),
                )
            summary_page.draw_line(
                Point(48, y + 7), Point(564, y + 7),
                color=(0.45, 0.45, 0.45), width=0.35,
            )

        summary_page.insert_textbox(
            Rect(48, 535, 564, 613),
            "Rating mode: SIMULATED local prototype calculation. S04, S05 and "
            "S06 have no current premium because blocking review exceptions "
            "remain unresolved. Amounts are fictional and no payment is due.",
            fontsize=9, fontname="helv", color=(0, 0, 0), lineheight=1.3,
        )
        summary_page.insert_textbox(
            Rect(48, 630, 564, 692),
            "This report is for software testing only. It is not issued by an "
            "insurance company and does not represent a policy, premium quote, "
            "invoice, coverage decision or payment obligation.",
            fontsize=9, fontname="helv", color=(0, 0, 0), lineheight=1.3,
        )

        for page_number, start_index in ((2, 0), (3, 3)):
            detail_page = document.new_page(width=612, height=792)
            add_page_header(detail_page, company_name, report_code, page_number)
            detail_page.insert_text(
                Point(48, 157), "Supporting scenario inputs",
                fontsize=10, fontname="hebo", color=(0, 0, 0),
            )
            y = 184
            for scenario_text in SCENARIO_TEXT[start_index:start_index + 3]:
                lines = scenario_text.splitlines()
                detail_page.insert_text(
                    Point(48, y), lines[0], fontsize=9.5,
                    fontname="hebo", color=(0, 0, 0),
                )
                y += 17
                for line in lines[1:]:
                    detail_page.insert_text(
                        Point(60, y), line, fontsize=8.5,
                        fontname="helv", color=(0, 0, 0),
                    )
                    y += 13
                if lines[0].startswith("S06:"):
                    detail_page.insert_text(
                        Point(60, y), "Conflicting source instructions:",
                        fontsize=8.5, fontname="hebo", color=(0, 0, 0),
                    )
                    y += 13
                    for statement in (
                        "Survey limit instruction: use 100/300.",
                        "Survey limit instruction: use 250/500.",
                    ):
                        detail_page.insert_text(
                            Point(72, y), statement, fontsize=8.5,
                            fontname="helv", color=(0, 0, 0),
                        )
                        y += 13
                y += 17

            detail_page.insert_text(
                Point(48, 710),
                "Synthetic input details only; no real policyholder information.",
                fontsize=8, fontname="helv", color=(0, 0, 0),
            )

        filename = f"miranova_synthetic_report_{report_code.lower()}.pdf"
        output_path = upload_folder / filename
        output_path.write_bytes(document.tobytes())
        document.close()
        paths.append(output_path)
    return paths


def _create_demo_office_samples(upload_folder: Path) -> tuple[Path, Path]:
    upload_folder.mkdir(parents=True, exist_ok=True)
    docx_path = upload_folder / "miranova_synthetic_survey_2027_scenarios.docx"
    xlsx_path = upload_folder / "miranova_synthetic_survey_2027_scenarios.xlsx"

    document = WordDocument()
    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    document.add_heading("Miranova Premium Survey Instructions", level=0)
    marker = document.add_paragraph()
    marker_run = marker.add_run("SYNTHETIC DATA ONLY")
    marker_run.bold = True
    document.add_paragraph(
        "Private Passenger Auto · Survey MIR-DOI-Survey-2027.01 · "
        "Effective date 2027-01-01"
    )
    document.add_paragraph(
        "Scenario fields are arranged in a table. Blank cells are intentionally "
        "missing inputs and must not be inferred."
    )
    table = document.add_table(rows=1, cols=len(OFFICE_SCENARIO_HEADERS))
    table.style = "Light Shading Accent 1"
    for cell, header in zip(table.rows[0].cells, OFFICE_SCENARIO_HEADERS):
        cell.text = header
    for values in OFFICE_SCENARIO_ROWS:
        cells = table.add_row().cells
        for cell, value in zip(cells, values):
            cell.text = "" if value is None else str(value)
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(8)
    document.add_heading("Review notes", level=1)
    document.add_paragraph("S03: The home discount is expected; the Discounts cell is intentionally blank.")
    document.add_paragraph("S04: The clean-driver scenario uses an inconsistent tier for reviewer attention.")
    document.add_paragraph("S05: The Deductible cell is intentionally blank.")
    document.add_paragraph("S06: The limits are intentionally ambiguous.")
    document.add_heading("Conflicting limit statements", level=1)
    document.add_paragraph("Survey limit instruction: use 100/300.")
    document.add_paragraph("Survey limit instruction: use 250/500.")
    document.save(str(docx_path))

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Scenarios"
    worksheet.append(["SYNTHETIC DATA ONLY"])
    worksheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(OFFICE_SCENARIO_HEADERS))
    worksheet["A1"].font = Font(bold=True, color="FFFFFF", size=14)
    worksheet["A1"].fill = PatternFill("solid", fgColor="173B46")
    worksheet.append(["State", "Miranova"])
    worksheet.append(["Line of business", "Private Passenger Auto"])
    worksheet.append(["Survey version", SURVEY_VERSION])
    worksheet.append(["Effective date", "2027-01-01"])
    header_row = worksheet.max_row + 1
    worksheet.append(OFFICE_SCENARIO_HEADERS)
    for cell in worksheet[header_row]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="176D63")
        cell.alignment = Alignment(wrap_text=True)
    for values in OFFICE_SCENARIO_ROWS:
        worksheet.append(values)
    worksheet.freeze_panes = f"A{header_row + 1}"
    worksheet.auto_filter.ref = f"A{header_row}:H{worksheet.max_row}"
    for column, width in zip("ABCDEFGH", (42, 19, 15, 17, 34, 15, 18, 12)):
        worksheet.column_dimensions[column].width = width
    worksheet.sheet_view.showGridLines = False

    instructions = workbook.create_sheet("Instructions")
    instructions.append(["SYNTHETIC DATA ONLY"])
    instructions["A1"].font = Font(bold=True, color="FFFFFF", size=14)
    instructions["A1"].fill = PatternFill("solid", fgColor="173B46")
    instructions.append(["Review note: S03 home discount is expected but not supplied."])
    instructions.append(["Review note: S04 has a tier mismatch."])
    instructions.append(["Review note: S05 deductible is intentionally missing."])
    instructions.append(["Review note: S06 has ambiguous limits."])
    instructions.append(["Survey limit instruction: use 100/300."])
    instructions.append(["Survey limit instruction: use 250/500."])
    instructions.column_dimensions["A"].width = 90
    instructions.sheet_view.showGridLines = False
    workbook.save(xlsx_path)
    return docx_path, xlsx_path


def _ensure_roles_and_users() -> None:
    roles = {}
    for _, _, role_name in DEMO_ACCOUNTS:
        role = Role.query.filter_by(name=role_name).first()
        if role is None:
            role = Role(name=role_name)
            db.session.add(role)
            db.session.flush()
        roles[role_name] = role

    for username, email, role_name in DEMO_ACCOUNTS:
        if User.query.filter_by(username=username).first():
            continue
        password = getpass(f"Set local demo password for {username}: ")
        if len(password) < 12:
            raise ValueError("Demo passwords must contain at least 12 characters")
        user = User(username=username, email=email, role=roles[role_name])
        user.set_password(password)
        db.session.add(user)
    db.session.commit()


def _add_historical_records() -> None:
    prior_values = {
        "MIR-DOI-Survey-2025.01": {
            "S01": 880, "S02": 1050, "S03": 930,
            "S04": 1120, "S05": 900, "S06": 920,
        },
        "MIR-DOI-Survey-2026.01": {
            "S01": 940, "S02": 1200, "S03": 970,
            "S04": 1180, "S05": 960, "S06": 980,
        },
    }
    prior_inputs = {
        "MIR-DOI-Survey-2026.01": {
            "S01": {
                "inputs": {
                    "driver_profile": "clean", "vehicle_year": 2025,
                    "vehicle_type": "sedan", "limits": "standard",
                    "deductible": "500", "discounts": "none", "tier": "T1",
                },
                "rating_factors": {"base_premium": 940.0},
            },
            "S02": {
                "inputs": {
                    "driver_profile": "young", "vehicle_year": 2024,
                    "vehicle_type": "sedan", "limits": "standard",
                    "deductible": "1000", "discounts": "none", "tier": "T2",
                },
                "rating_factors": {
                    "base_premium": 1000.0, "age_factor_young": 1.20,
                },
            },
            "S03": {
                "inputs": {
                    "driver_profile": "experienced", "vehicle_year": 2023,
                    "vehicle_type": "sedan", "limits": "standard",
                    "deductible": "500", "discounts": "none", "tier": "T1",
                },
                "rating_factors": {
                    "base_premium": 1000.0, "age_factor_experienced": 0.97,
                },
            },
            "S04": {
                "inputs": {
                    "driver_profile": "clean", "vehicle_year": 2022,
                    "vehicle_type": "sedan", "limits": "standard",
                    "deductible": "500", "discounts": "none", "tier": "T1",
                },
                "rating_factors": {"base_premium": 1180.0},
            },
            "S05": {
                "inputs": {
                    "driver_profile": "clean", "vehicle_year": 2021,
                    "vehicle_type": "sedan", "limits": "standard",
                    "deductible": None, "discounts": "none", "tier": "T1",
                },
                "rating_factors": {"base_premium": 960.0},
            },
            "S06": {
                "inputs": {
                    "driver_profile": "experienced", "vehicle_year": 2020,
                    "vehicle_type": "sedan", "limits": "100/300 or 250/500",
                    "deductible": "500", "discounts": "none", "tier": "T1",
                },
                "rating_factors": {"base_premium": 980.0},
            },
        },
    }
    for version, scenarios in prior_inputs.items():
        for scenario_code, snapshot in scenarios.items():
            snapshot["source_reference"] = (
                f"Synthetic prior-year snapshot · {version} · {scenario_code}"
            )
    for version, premiums in prior_values.items():
        effective_year = version.rsplit("-", 1)[1].split(".", 1)[0]
        survey = HistoricalSurvey.query.filter_by(survey_version=version).first()
        if survey is None:
            survey = HistoricalSurvey(
                survey_version=version,
                effective_date=f"{effective_year}-01-01",
                template_version=version[-5:],
            )
            db.session.add(survey)
        for scenario_code, premium in premiums.items():
            record = HistoricalPremium.query.filter_by(
                historical_survey_id=survey.id,
                scenario_code=scenario_code,
            ).first() if survey.id else None
            if record is None:
                record = HistoricalPremium(
                    scenario_code=scenario_code,
                    prior_premium=premium,
                    factor_version=f"MIR-Factors-{version[-5:]}",
                    change_note=(
                        "Synthetic prior factor set; documented for comparison only."
                    ),
                )
                survey.premiums.append(record)
            record.prior_premium = premium
            record.factor_version = f"MIR-Factors-{version[-5:]}"
            record.change_note = (
                "Synthetic prior factor set; documented for comparison only."
            )
            record.input_snapshot = (
                json.dumps(prior_inputs[version][scenario_code])
                if version in prior_inputs else None
            )
    db.session.flush()


def seed_demo_data() -> None:
    app_config = Config()
    app_config.AI_PROVIDER = "deterministic"
    app = create_app(app_config)
    with app.app_context():
        db.create_all()
        upgrade_local_schema()
        _ensure_roles_and_users()

        upload_folder = Path(app.config["UPLOAD_FOLDER"])
        upload_folder.mkdir(parents=True, exist_ok=True)
        existing = SurveyUpload.query.filter_by(survey_version=SURVEY_VERSION).first()
        _add_historical_records()
        db.session.commit()
        if existing:
            analyst = User.query.filter_by(username="analyst").first()
            if existing.created_by_id is None and analyst is not None:
                existing.created_by_id = analyst.id
                record_event(
                    "SurveyUpload", existing.id, "seed_owner_assigned",
                    None, "Assigned existing synthetic packet to the Analyst workspace",
                )
                db.session.commit()
            print(f"Synthetic survey already exists (upload ID {existing.id}).")
            return

        _create_demo_office_samples(upload_folder)
        _create_demo_scenario_pdfs(upload_folder)
        _create_demo_company_reports(upload_folder)

        pdf_path = upload_folder / "miranova_synthetic_survey_2027_formatted.pdf"
        pdf_path.write_bytes(_create_demo_pdf())

        upload = SurveyUpload(
            name="Miranova synthetic DOI premium survey",
            state="Miranova",
            line_of_business="Private Passenger Auto",
            survey_version=SURVEY_VERSION,
            effective_date="2027-01-01",
            status="Uploaded",
            created_by_id=User.query.filter_by(username="analyst").one().id,
        )
        upload.documents.append(Document(
            filename=pdf_path.name,
            file_type="pdf",
            storage_path=str(pdf_path.resolve()),
            status="Uploaded",
        ))
        db.session.add(upload)
        db.session.flush()
        record_event(
            "SurveyUpload", upload.id, "synthetic_upload_seeded",
            None, "SYNTHETIC DATA",
        )
        db.session.commit()

        extraction = extract_from_document(upload.documents[0], None)
        if extraction.get("error"):
            raise RuntimeError(f"Synthetic demo document extraction failed: {extraction['error']}")
        upload.status = "Extracted"
        db.session.commit()

        for scenario in Scenario.query.filter_by(upload_id=upload.id).order_by(
            Scenario.scenario_code
        ):
            run_validation(
                scenario, None,
                app.config["SURVEY_PREMIUM_MOVEMENT_THRESHOLD"],
            )
        db.session.commit()

        for scenario in Scenario.query.filter_by(upload_id=upload.id).order_by(
            Scenario.scenario_code
        ):
            open_blocker = any(
                exception.is_blocking and exception.status == "Open"
                for exception in scenario.anomalies
            )
            if open_blocker:
                continue
            run_rating(scenario, None, "SIMULATED_RATING_ENGINE")
            run_anomaly_checks(
                scenario, None,
                app.config["SURVEY_PREMIUM_MOVEMENT_THRESHOLD"],
            )
            db.session.flush()
        db.session.commit()
        print(
            f"Seeded {SURVEY_VERSION}: {Scenario.query.filter_by(upload_id=upload.id).count()} "
            "synthetic scenarios, two historical versions, validation findings, "
            "and simulated rating runs."
        )
        print("Demo users: analyst, reviewer, admin. Use the passwords you set above.")


if __name__ == "__main__":
    seed_demo_data()
