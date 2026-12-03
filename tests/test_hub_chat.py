from pathlib import Path

from app.main import FRONTEND_BUILD, index
from app.services import hub_assistant


def test_hub_reports_only_the_model_call_time(monkeypatch):
    monkeypatch.setattr(hub_assistant, "route_hub_query", lambda *args, **kwargs: {"message": "reference"})
    monkeypatch.setattr(hub_assistant.local_llm, "status", lambda: {"configured_model_installed": True})
    monkeypatch.setattr(hub_assistant.local_llm, "generate_text", lambda **kwargs: "Answer $x$")
    ticks = iter((100.0, 103.2))
    monkeypatch.setattr(hub_assistant, "perf_counter", lambda: next(ticks))

    answer = hub_assistant.answer_hub("Explain a concept")
    assert answer["answer"] == "Answer $x$"
    assert answer["model_answer"] is True
    assert answer["response_meta"] == {"model_elapsed_ms": 3200}
    assert "response_meta" not in hub_assistant.answer_hub("Explain a concept", use_llm=False)


def test_hub_model_failure_does_not_publish_model_timing(monkeypatch):
    monkeypatch.setattr(hub_assistant, "route_hub_query", lambda *args, **kwargs: {"message": "reference"})
    monkeypatch.setattr(hub_assistant.local_llm, "status", lambda: {"configured_model_installed": True})

    def fail(**kwargs):
        raise hub_assistant.local_llm.LocalLLMError("unavailable")

    monkeypatch.setattr(hub_assistant.local_llm, "generate_text", fail)
    answer = hub_assistant.answer_hub("Explain a concept")
    assert "model_warning" in answer
    assert "response_meta" not in answer


def test_index_assets_follow_release_file():
    version = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
    assert FRONTEND_BUILD == version
    response = index()
    assert response.headers["x-nrv-frontend-build"] == version
    assert f'hub-chat-renderer.js?v={version}"' in response.body.decode()
