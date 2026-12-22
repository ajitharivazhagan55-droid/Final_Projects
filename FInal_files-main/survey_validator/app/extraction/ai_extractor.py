import json
import math
import re
import httpx
from flask import current_app


SYSTEM_PROMPT = """You are a document parser for insurance DOI premium survey instructions.
Extract scenarios, requirements, ambiguities and conflicts from the provided text.
Respond ONLY with valid JSON matching this exact schema:
{
  "scenarios": [{
    "id":"S01","description":"","source_text":"","page_number":1,"confidence":0.0,
    "fields":{"driver_profile":null,"vehicle_year":null,"vehicle_type":null,
      "limits":null,"deductible":null,"discounts":null,"tier":null}
  }],
  "requirements": [{"type":"coverage","description":"","source_text":"",
    "page_number":1,"confidence":0.0}],
  "ambiguities": [{"description":"","source_text":""}],
  "conflicts": [{"description":"","source_text":""}],
  "citations": []
}
Use only values explicitly present in source text. Preserve ambiguous or conflicting
values as written. Include an exact source excerpt and its page number for each
scenario and requirement. Never invent regulatory requirements or rating factors."""

SCENARIO_FIELDS = (
    "driver_profile",
    "vehicle_year",
    "vehicle_type",
    "limits",
    "deductible",
    "discounts",
    "tier",
)
REQUIREMENT_TYPES = {
    "effective_date",
    "coverage",
    "deductible",
    "discount",
    "tier",
    "limit",
}


def _normalize_source_text(value: str) -> str:
    return " ".join(value.split()).casefold()


def _valid_source_item(item: dict, pages_by_number: dict[int, str]) -> bool:
    page_number = item.get("page_number")
    source_text = item.get("source_text")
    if (
        isinstance(page_number, bool)
        or not isinstance(page_number, int)
        or page_number not in pages_by_number
        or not isinstance(source_text, str)
        or not source_text.strip()
    ):
        return False
    return _normalize_source_text(source_text) in _normalize_source_text(
        pages_by_number[page_number]
    )


def _valid_confidence(value) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and 0 <= value <= 1
    )


def _call_ollama(prompt: str) -> dict | None:
    base_url = current_app.config["OLLAMA_BASE_URL"]
    model = current_app.config["OLLAMA_MODEL"]
    timeout = current_app.config["AI_TIMEOUT_SECONDS"]
    try:
        resp = httpx.post(
            f"{base_url}/api/generate",
            json={"model": model, "prompt": prompt, "stream": False, "system": SYSTEM_PROMPT},
            timeout=timeout,
        )
        resp.raise_for_status()
        raw = resp.json().get("response", "")
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(raw[start:end])
    except Exception as exc:
        current_app.logger.warning("Ollama call failed: %s", exc)
    return None


def ai_extract(pages: list[dict]) -> dict | None:
    valid_pages = [
        page for page in pages
        if (
            isinstance(page.get("page"), int)
            and not isinstance(page.get("page"), bool)
            and isinstance(page.get("text"), str)
        )
    ]
    if not valid_pages:
        return None
    pages_by_number = {page["page"]: page["text"] for page in valid_pages}
    text_chunk = "\n\n".join(
        f"PAGE {page['page']}:\n{page['text']}" for page in valid_pages
    )[:12000]
    prompt = f"Extract from this survey document:\n\n{text_chunk}"
    result = _call_ollama(prompt)
    if not isinstance(result, dict):
        return None
    scenarios = result.get("scenarios")
    requirements = result.get("requirements", [])
    if not isinstance(scenarios, list) or not isinstance(requirements, list):
        return None
    if not all(isinstance(item, dict) for item in scenarios + requirements):
        return None
    for item in scenarios:
        confidence = item.get("confidence")
        code = item.get("id")
        fields = item.get("fields", {})
        if (
            not isinstance(code, str)
            or re.fullmatch(r"S0?[1-6]", code.strip(), re.IGNORECASE) is None
            or not isinstance(item.get("description", ""), str)
            or not _valid_confidence(confidence)
            or not isinstance(fields, dict)
            or not _valid_source_item(item, pages_by_number)
        ):
            return None
        if any(
            name not in SCENARIO_FIELDS
            or (
                value is not None
                and (
                    isinstance(value, bool)
                    or not isinstance(value, (str, int))
                    or len(str(value)) > 200
                )
            )
            for name, value in fields.items()
        ):
            return None
    for item in requirements:
        if (
            item.get("type") not in REQUIREMENT_TYPES
            or not isinstance(item.get("description"), str)
            or not item["description"].strip()
            or not _valid_confidence(item.get("confidence"))
            or not _valid_source_item(item, pages_by_number)
        ):
            return None
    for item in scenarios + requirements:
        item["extraction_method"] = "ollama"
    return result
