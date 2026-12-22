from pathlib import Path
import re


_HEADER_ALIASES = {
    "scenario": "scenario_code",
    "scenario code": "scenario_code",
    "scenario id": "scenario_code",
    "scenario number": "scenario_code",
    "test case": "scenario_code",
    "test case id": "scenario_code",
    "driver": "driver_profile",
    "driver type": "driver_profile",
    "driver profile": "driver_profile",
    "year": "vehicle_year",
    "model year": "vehicle_year",
    "vehicle year": "vehicle_year",
    "vehicle": "vehicle_type",
    "body style": "vehicle_type",
    "vehicle type": "vehicle_type",
    "limit": "limits",
    "limits": "limits",
    "coverage limits": "limits",
    "liability limits": "limits",
    "deductible": "deductible",
    "discount": "discounts",
    "discounts": "discounts",
    "tier": "tier",
    "rating tier": "tier",
}
_FIELD_LABELS = {
    "driver_profile": "Driver profile",
    "vehicle_year": "Vehicle year",
    "vehicle_type": "Vehicle type",
    "limits": "Limits",
    "deductible": "Deductible",
    "discounts": "Discounts",
    "tier": "Tier",
}


def _row_text(values) -> str:
    return " | ".join(
        str(value).strip() for value in values
        if value is not None and str(value).strip()
    )


def _header_columns(values) -> dict[str, int] | None:
    columns = {}
    for index, value in enumerate(values):
        if value is None:
            continue
        label = " ".join(re.sub(r"[^a-z0-9]+", " ", str(value).lower()).split())
        field_name = _HEADER_ALIASES.get(label)
        if field_name and field_name not in columns:
            columns[field_name] = index
    if "scenario_code" not in columns or len(columns) < 3:
        return None
    return columns


def _normalize_scenario_row(
    headers: list,
    values: list,
    columns: dict[str, int],
) -> dict | None:
    scenario_index = columns["scenario_code"]
    if scenario_index >= len(values) or values[scenario_index] is None:
        return None
    scenario_value = str(values[scenario_index]).strip()
    code_match = re.search(r"\bS0?([1-6])\b", scenario_value, re.IGNORECASE)
    if code_match is None:
        return None

    scenario_code = f"S{int(code_match.group(1)):02d}"
    description = scenario_value[code_match.end():].strip(" :-.\t")
    lines = [f"{scenario_code}: {description or 'tabular survey scenario'}"]
    raw_values = []
    for index, value in enumerate(values):
        if value is None or not str(value).strip():
            continue
        header = (
            str(headers[index]).strip()
            if index < len(headers) and headers[index] is not None
            else f"Column {index + 1}"
        )
        raw_values.append(f"{header}: {str(value).strip()}")
    for field_name, index in columns.items():
        if index >= len(values) or values[index] is None:
            continue
        value = str(values[index]).strip()
        if not value:
            continue
        if field_name != "scenario_code":
            lines.append(f"{_FIELD_LABELS[field_name]}: {value}")
    return {
        "text": "\n".join(lines),
        "source_text": " | ".join(raw_values),
    }


def parse_pdf(path: Path) -> list[dict]:
    import fitz
    doc = fitz.open(str(path))
    pages = []
    for i, page in enumerate(doc):
        text = page.get_text()
        if text.strip():
            pages.append({"page": i + 1, "text": text})
    doc.close()
    return pages


def parse_docx(path: Path) -> list[dict]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    chunks = []
    page_number = 0
    paragraph_number = 0
    table_number = 0
    for block in doc.iter_inner_content():
        if isinstance(block, Paragraph):
            paragraph_number += 1
            text = block.text.strip()
            if text:
                page_number += 1
                chunks.append({
                    "page": page_number,
                    "text": text,
                    "source_text": text,
                    "section_ref": f"Paragraph {paragraph_number}",
                })
        elif isinstance(block, Table):
            table_number += 1
            rows = [
                [cell.text.strip() for cell in row.cells]
                for row in block.rows
            ]
            headers = rows[0] if rows else []
            columns = _header_columns(headers)
            for row_number, values in enumerate(rows, start=1):
                source_text = _row_text(values)
                if not source_text:
                    continue
                page_number += 1
                normalized = (
                    _normalize_scenario_row(headers, values, columns)
                    if columns and row_number > 1
                    else None
                )
                chunks.append({
                    "page": page_number,
                    "text": normalized["text"] if normalized else source_text,
                    "source_text": (
                        normalized["source_text"] if normalized else source_text
                    ),
                    "section_ref": f"Table {table_number}, row {row_number}",
                })
    return chunks


def parse_xlsx(path: Path) -> list[dict]:
    from openpyxl import load_workbook
    wb = load_workbook(str(path), read_only=True, data_only=True)
    chunks = []
    row_num = 0
    for ws in wb.worksheets:
        headers = []
        columns = None
        for row_index, row in enumerate(ws.iter_rows(values_only=True), start=1):
            row_num += 1
            values = list(row)
            source_text = _row_text(values)
            if not source_text:
                continue
            detected_columns = _header_columns(values)
            if detected_columns:
                headers = values
                columns = detected_columns
                text = source_text
            else:
                normalized = (
                    _normalize_scenario_row(headers, values, columns)
                    if columns else None
                )
                text = normalized["text"] if normalized else source_text
                if normalized:
                    source_text = normalized["source_text"]
            chunks.append({
                "page": row_num,
                "text": text,
                "source_text": source_text,
                "sheet": ws.title,
                "section_ref": f"{ws.title}, row {row_index}",
            })
    wb.close()
    return chunks


def parse_document(path: Path) -> list[dict]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return parse_pdf(path)
    if ext == ".docx":
        return parse_docx(path)
    if ext in (".xlsx", ".xls"):
        return parse_xlsx(path)
    return [{"page": 1, "text": path.read_text(errors="replace")}]
