import re

SCENARIO_DESCRIPTIONS = {
    "S01": "Clean driver, 2025 sedan, standard limits",
    "S02": "Young driver, 2024 SUV, higher limits",
    "S03": "Experienced driver, home discount",
    "S04": "One-way tier mismatch",
    "S05": "One missing deductible or credit input",
    "S06": "Ambiguous limit instruction",
}

SCENARIO_START = re.compile(r"^\s*(S0?[1-6])\b(?:\s*[:.-]\s*|\s+)?(.*)$", re.IGNORECASE)
SCENARIO_CODE = re.compile(r"\b(S0?[1-6])\b", re.IGNORECASE)
FIELD_PATTERNS = {
    "driver_profile": re.compile(r"\bdriver(?:\s+profile)?\s*[:=]\s*([^;|\n.]+)", re.I),
    "vehicle_year": re.compile(r"\bvehicle\s+year\s*[:=]\s*(\d{4})\b", re.I),
    "vehicle_type": re.compile(r"\bvehicle\s+type\s*[:=]\s*([^;|\n.]+)", re.I),
    "limits": re.compile(r"\blimits?\s*[:=]\s*([^;|\n.]+)", re.I),
    "deductible": re.compile(r"\bdeductible\s*[:=]\s*\$?([^;|\n.]+)", re.I),
    "discounts": re.compile(r"\bdiscounts?\s*[:=]\s*([^;|\n.]+)", re.I),
    "tier": re.compile(r"\btier\s*[:=]\s*([A-Z0-9]+)", re.I),
}

CONFLICT_LINE = re.compile(
    r"^\s*(?:survey\s+)?(limit|deductible|discount|tier)\s+instruction\s*[:=]\s*(.+?)\s*$",
    re.IGNORECASE,
)


def _scenario_sections(pages: list[dict]) -> list[dict]:
    sections = []
    for page in pages:
        lines = page["text"].splitlines()
        current = None
        for line in lines:
            match = SCENARIO_START.match(line)
            if match:
                if current is not None:
                    sections.append(current)
                code = match.group(1).upper()
                code = f"S{int(code[1:]):02d}"
                current = {
                    "scenario_code": code,
                    "lines": [line],
                    "page_number": page["page"],
                }
            elif current is not None:
                current["lines"].append(line)
        if current is not None:
            sections.append(current)
    return sections


def extract_scenarios(pages: list[dict]) -> list[dict]:
    found = []
    seen = set()
    for section in _scenario_sections(pages):
        code = section["scenario_code"]
        if code in seen:
            continue
        seen.add(code)
        source_text = "\n".join(section["lines"]).strip()
        fields = {}
        for field, pattern in FIELD_PATTERNS.items():
            match = pattern.search(source_text)
            fields[field] = match.group(1).strip() if match else None
        found.append({
            "scenario_code": code,
            "description": SCENARIO_DESCRIPTIONS[code],
            "confidence": 0.90 if source_text else 0.0,
            "source_text": source_text,
            "page_number": section["page_number"],
            "extraction_method": "deterministic",
            **fields,
        })
    return found


def find_conflicting_instructions(pages: list[dict]) -> list[dict]:
    grouped = {}
    for page in pages:
        for line in page["text"].splitlines():
            match = CONFLICT_LINE.match(line)
            if match:
                field = match.group(1).lower()
                grouped.setdefault(field, []).append({
                    "text": line.strip(),
                    "page_number": page["page"],
                    "value": match.group(2).strip(),
                })
    conflicts = []
    for field, statements in grouped.items():
        distinct_values = {item["value"].casefold() for item in statements}
        if len(distinct_values) > 1:
            conflicts.append({"field": field, "statements": statements})
    return conflicts


def extract_requirements(pages: list[dict]) -> list[dict]:
    reqs = []
    for kw, rtype in [
        ("effective date", "effective_date"),
        ("coverage", "coverage"),
        ("deductible", "deductible"),
        ("discount", "discount"),
        ("tier", "tier"),
        ("limit", "limit"),
    ]:
        for page in pages:
            if kw.lower() in page["text"].lower():
                reqs.append({
                    "requirement_type": rtype,
                    "description": f"Requirement for {rtype} found on page {page['page']}",
                    "confidence": 0.75,
                    "source_text": page["text"][:200],
                    "page_number": page["page"],
                    "extraction_method": "deterministic",
                })
                break
    return reqs
