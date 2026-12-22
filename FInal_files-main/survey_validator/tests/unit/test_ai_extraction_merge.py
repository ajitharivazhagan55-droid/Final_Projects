from app.extraction import ai_extractor
from app.extraction.service import _merge_ai_requirements, _merge_ai_scenarios


def test_ai_extractor_rejects_unverifiable_citations(monkeypatch):
    payload = {
        "scenarios": [{
            "id": "S01",
            "description": "Baseline",
            "source_text": "S01: Baseline\nLimits are 100/300.",
            "page_number": 1,
            "confidence": 0.9,
            "fields": {"limits": "100/300"},
        }],
        "requirements": [],
    }
    monkeypatch.setattr(ai_extractor, "_call_ollama", lambda _: payload)
    pages = [{"page": 1, "text": "S01: Baseline\nLimits are 100/300."}]

    assert ai_extractor.ai_extract(pages) is payload

    payload["scenarios"][0]["source_text"] = "S01: Baseline\nLimits are 250/500."
    assert ai_extractor.ai_extract(pages) is None


def test_ai_scenario_adds_only_values_supported_by_its_page_citation():
    pages = [{
        "page": 2,
        "text": "S01: Baseline\nBodily limits are 100/300.",
    }]
    ai_scenarios = [{
        "id": "S01",
        "description": "Baseline",
        "source_text": "S01: Baseline\nBodily limits are 100/300.",
        "page_number": 2,
        "confidence": 0.9,
        "fields": {
            "limits": "100/300",
            "driver_profile": "young",
        },
    }]

    scenarios = _merge_ai_scenarios(ai_scenarios, [], pages)

    assert len(scenarios) == 1
    assert scenarios[0]["limits"] == "100/300"
    assert scenarios[0]["driver_profile"] is None
    assert scenarios[0]["page_number"] == 2
    assert scenarios[0]["extraction_method"] == "ollama"


def test_ai_scenario_cannot_override_a_deterministic_value():
    pages = [{
        "page": 1,
        "text": "S01: Baseline\nDriver profile: clean",
    }]
    deterministic = [{
        "scenario_code": "S01",
        "description": "Baseline",
        "source_text": "S01: Baseline\nDriver profile: clean",
        "page_number": 1,
        "confidence": 0.9,
        "driver_profile": "clean",
    }]
    ai_scenarios = [{
        "id": "S01",
        "description": "Baseline",
        "source_text": "S01: Baseline\nDriver profile: clean",
        "page_number": 1,
        "confidence": 0.95,
        "fields": {"driver_profile": "young"},
    }]

    scenarios = _merge_ai_scenarios(ai_scenarios, deterministic, pages)

    assert scenarios[0]["driver_profile"] == "clean"


def test_ai_requirement_requires_an_exact_page_citation():
    pages = [{"page": 1, "text": "Coverage: liability only"}]
    ai_requirements = [
        {
            "type": "coverage",
            "description": "Coverage instruction",
            "source_text": "Coverage: liability only",
            "page_number": 1,
            "confidence": 0.8,
        },
        {
            "type": "limit",
            "description": "Unsupported limit",
            "source_text": "Limits: 500/1000",
            "page_number": 1,
            "confidence": 0.9,
        },
    ]

    requirements = _merge_ai_requirements(ai_requirements, [], pages)

    assert len(requirements) == 1
    assert requirements[0]["requirement_type"] == "coverage"
    assert requirements[0]["source_text"] == "Coverage: liability only"
    assert requirements[0]["extraction_method"] == "ollama"
