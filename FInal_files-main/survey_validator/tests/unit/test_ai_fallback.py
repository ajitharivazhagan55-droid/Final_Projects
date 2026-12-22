import httpx

import app as app_module
from app.config import Config
from app.extraction import ai_extractor


def test_app_uses_deterministic_extraction_when_ollama_is_unavailable(monkeypatch):
    config = Config()
    config.AI_PROVIDER = "ollama"

    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("local model service unavailable")

    monkeypatch.setattr(app_module.httpx, "get", unavailable)
    application = app_module.create_app(config)

    assert application.config["AI_PROVIDER"] == "deterministic"
    assert application.config["AI_FALLBACK_REASON"] == (
        "Ollama or the configured model is unavailable"
    )
    health = application.test_client().get("/api/health")
    assert health.json["ai_provider"] == "deterministic"
    assert health.json["ai_fallback_reason"] == (
        "Ollama or the configured model is unavailable"
    )


def test_ai_extractor_rejects_invalid_confidence_before_merge(app, monkeypatch):
    monkeypatch.setattr(
        ai_extractor,
        "_call_ollama",
        lambda prompt: {
            "scenarios": [{"id": "S01", "confidence": 1.5}],
            "requirements": [],
        },
    )
    with app.app_context():
        assert ai_extractor.ai_extract([{"page": 1, "text": "synthetic input"}]) is None
