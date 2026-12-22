from pathlib import Path
from flask import current_app
from ..extensions import db
from ..models.survey import (
    AnomalyException, Document, SourceInstruction, ExtractedRequirement,
    Scenario, ScenarioMapping
)
from ..audit import record_event
from .parsers import parse_document
from .deterministic import (
    SCENARIO_DESCRIPTIONS,
    extract_scenarios,
    extract_requirements,
    find_conflicting_instructions,
)
from .ai_extractor import ai_extract


def _verification_status(confidence: float) -> str:
    if confidence >= 0.85:
        return "Needs Review"
    if confidence >= 0.60:
        return "Needs Review"
    return "Unverified"


def extract_from_document(doc: Document, actor_id: int | None) -> dict:
    path = Path(doc.storage_path)
    if not path.exists():
        doc.status = "Error"
        db.session.flush()
        return {"error": "File not found", "method": "none"}

    pages = parse_document(path)
    doc.page_count = len(pages)

    for page in pages:
        si = SourceInstruction(
            document_id=doc.id,
            source_text=page.get("source_text", page["text"])[:2000],
            page_number=page["page"],
            section_ref=page.get("section_ref", page.get("sheet")),
        )
        db.session.add(si)
    db.session.flush()

    provider = current_app.config.get("AI_PROVIDER", "deterministic")
    ai_result = None
    method = "deterministic"

    if provider == "ollama":
        ai_result = ai_extract(pages)
        if not ai_result:
            current_app.logger.info("AI extraction failed; using deterministic fallback")

    raw_scenarios = extract_scenarios(pages)
    raw_reqs = extract_requirements(pages)
    conflicts = find_conflicting_instructions(pages)

    if ai_result:
        raw_scenarios = _merge_ai_scenarios(
            ai_result.get("scenarios", []), raw_scenarios, pages
        )
        raw_reqs = _merge_ai_requirements(
            ai_result.get("requirements", []), raw_reqs, pages
        )
        if any(
            item.get("extraction_method") == "ollama"
            for item in raw_scenarios + raw_reqs
        ):
            method = "ollama"
        else:
            current_app.logger.info(
                "AI output added no source-verified fields; retaining deterministic extraction"
            )

    upload = doc.upload
    _save_scenarios(upload, raw_scenarios, doc)
    _save_requirements(upload, raw_reqs, doc)
    _save_conflicts(upload, conflicts, doc, actor_id)

    doc.status = "Extracted"
    doc.extraction_method = method

    record_event("Document", doc.id, "extraction_completed", actor_id,
                 f"method={method} pages={len(pages)} scenarios={len(raw_scenarios)}")
    db.session.flush()

    return {
        "method": method,
        "scenarios": len(raw_scenarios),
        "requirements": len(raw_reqs),
        "conflicts": len(conflicts),
    }


def _citation_text(item: dict, pages_by_number: dict[int, str]) -> str | None:
    page_number = item.get("page_number")
    source_text = item.get("source_text")
    if (
        not isinstance(page_number, int)
        or isinstance(page_number, bool)
        or page_number not in pages_by_number
        or not isinstance(source_text, str)
        or not source_text.strip()
    ):
        return None
    normalized_page = " ".join(pages_by_number[page_number].split()).casefold()
    normalized_source = " ".join(source_text.split()).casefold()
    return source_text if normalized_source in normalized_page else None


def _cited_value(value, source_text: str, field_name: str):
    if value is None or isinstance(value, bool):
        return None
    value_text = str(value).strip()
    normalized_source = " ".join(source_text.split()).casefold()
    if not value_text or " ".join(value_text.split()).casefold() not in normalized_source:
        return None
    if field_name == "vehicle_year" and value_text.isdigit():
        return int(value_text)
    return value_text


def _merge_ai_scenarios(
    ai_scenarios: list,
    det_scenarios: list,
    pages: list[dict],
) -> list[dict]:
    pages_by_number = {page["page"]: page["text"] for page in pages}
    merged = {scenario["scenario_code"]: scenario for scenario in det_scenarios}

    for ai_scenario in ai_scenarios:
        raw_code = ai_scenario.get("id", "")
        try:
            code = f"S{int(raw_code.strip().upper().lstrip('S')):02d}"
        except (AttributeError, ValueError):
            continue
        if code not in SCENARIO_DESCRIPTIONS:
            continue
        source_text = _citation_text(ai_scenario, pages_by_number)
        if source_text is None or code.casefold() not in source_text.casefold():
            continue

        cited_fields = {
            field_name: _cited_value(value, source_text, field_name)
            for field_name, value in ai_scenario.get("fields", {}).items()
            if field_name in {
                "driver_profile", "vehicle_year", "vehicle_type", "limits",
                "deductible", "discounts", "tier",
            }
        }
        if code in merged:
            scenario = merged[code]
            for field_name, value in cited_fields.items():
                if scenario.get(field_name) is None and value is not None:
                    scenario[field_name] = value
            if any(value is not None for value in cited_fields.values()):
                scenario["confidence"] = max(
                    scenario["confidence"],
                    float(ai_scenario["confidence"]),
                )
                scenario["extraction_method"] = "ollama"
            continue

        if not any(value is not None for value in cited_fields.values()):
            continue
        merged[code] = {
            "scenario_code": code,
            "description": SCENARIO_DESCRIPTIONS[code],
            "confidence": float(ai_scenario["confidence"]),
            "source_text": source_text,
            "page_number": ai_scenario["page_number"],
            "extraction_method": "ollama",
            **cited_fields,
        }
    return [merged[code] for code in sorted(merged)]


def _merge_ai_requirements(
    ai_requirements: list,
    det_requirements: list,
    pages: list[dict],
) -> list[dict]:
    pages_by_number = {page["page"]: page["text"] for page in pages}
    merged = list(det_requirements)
    existing = {
        (
            requirement["requirement_type"],
            " ".join(requirement["source_text"].split()).casefold(),
        )
        for requirement in merged
    }

    for item in ai_requirements:
        source_text = _citation_text(item, pages_by_number)
        requirement_type = item.get("type")
        key = (
            requirement_type,
            " ".join(source_text.split()).casefold() if source_text else "",
        )
        if (
            source_text is None
            or not isinstance(requirement_type, str)
            or key in existing
        ):
            continue
        merged.append({
            "requirement_type": requirement_type,
            "description": item["description"],
            "confidence": float(item["confidence"]),
            "source_text": source_text,
            "page_number": item["page_number"],
            "extraction_method": "ollama",
        })
        existing.add(key)
    return merged


def _save_scenarios(upload, raw_scenarios: list, doc: Document):
    existing_codes = {s.scenario_code for s in upload.scenarios}
    for rs in raw_scenarios:
        if rs["scenario_code"] in existing_codes:
            continue
        s = Scenario(
            upload_id=upload.id,
            scenario_code=rs["scenario_code"],
            description=rs.get("description", ""),
            driver_profile=rs.get("driver_profile"),
            vehicle_year=rs.get("vehicle_year"),
            vehicle_type=rs.get("vehicle_type"),
            limits=rs.get("limits"),
            deductible=rs.get("deductible"),
            discounts=rs.get("discounts"),
            tier=rs.get("tier"),
            edge_condition=rs.get("description", ""),
        )
        db.session.add(s)
        db.session.flush()

        instruction = SourceInstruction.query.filter_by(
            document_id=doc.id, page_number=rs.get("page_number")
        ).first()
        source_excerpt = (
            instruction.source_text if instruction else rs.get("source_text", "")
        )
        confidence = rs.get("confidence", 0.55)
        for field_name in (
            "driver_profile", "vehicle_year", "vehicle_type", "limits",
            "deductible", "discounts", "tier",
        ):
            value = rs.get(field_name)
            mapping = ScenarioMapping(
                scenario_id=s.id,
                source_instruction_id=instruction.id if instruction else None,
                field_name=field_name,
                mapped_value=None if value is None else str(value),
                source_text=source_excerpt[:500],
                confidence=confidence,
                verification_status=_verification_status(confidence),
            )
            db.session.add(mapping)


def _save_requirements(upload, raw_reqs: list, doc: Document):
    instructions = SourceInstruction.query.filter_by(document_id=doc.id).all()
    si_map = {si.page_number: si for si in instructions}
    for rr in raw_reqs:
        si = si_map.get(rr.get("page_number"))
        req = ExtractedRequirement(
            source_instruction_id=si.id if si else None,
            upload_id=upload.id,
            requirement_type=rr.get("requirement_type"),
            description=rr.get("description"),
            confidence=rr.get("confidence", 0.75),
            verification_status=_verification_status(rr.get("confidence", 0.75)),
            extraction_method=rr.get("extraction_method", "deterministic"),
        )
        db.session.add(req)


def _save_conflicts(upload, conflicts: list[dict], doc: Document, actor_id: int | None):
    scenario = Scenario.query.filter_by(
        upload_id=upload.id, scenario_code="S06"
    ).first()
    instructions_by_page = {
        instruction.page_number: instruction
        for instruction in SourceInstruction.query.filter_by(
            document_id=doc.id
        ).all()
    }
    for conflict in conflicts:
        statements = conflict["statements"]
        cited_statements = []
        for item in statements:
            instruction = instructions_by_page.get(item["page_number"])
            location = (
                instruction.section_ref
                if instruction and instruction.section_ref
                else f"page {item['page_number']}"
            )
            cited_statements.append(f"{location}: {item['text']}")
        excerpt = " | ".join(cited_statements)
        if AnomalyException.query.filter_by(
            upload_id=upload.id,
            rule_id="VR06",
            observed_value=excerpt,
            status="Open",
        ).first():
            continue
        exception = AnomalyException(
            scenario_id=scenario.id if scenario else None,
            upload_id=upload.id,
            rule_id="VR06",
            exception_type="Conflicting instructions",
            severity="Critical",
            affected_field=conflict["field"],
            observed_value=excerpt,
            expected_behavior="Preserve both source statements and require reviewer resolution.",
            is_blocking=True,
            status="Open",
        )
        db.session.add(exception)
        db.session.flush()
        record_event(
            "AnomalyException", exception.id, "conflict_detected",
            actor_id, excerpt,
        )
