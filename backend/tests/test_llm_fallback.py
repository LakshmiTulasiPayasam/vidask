import pytest

from app.config import settings
from app.services import llm


class Err(Exception):
    def __init__(self, code):
        super().__init__(f"error {code}")
        self.code = code


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(settings, "gemini_model", "old-model")
    monkeypatch.setattr(settings, "gemini_fallback_models", "")
    monkeypatch.setattr(llm, "_discovered", None)
    monkeypatch.setattr(llm, "_discover", lambda exclude: ["new-model"])


def test_retries_503_then_succeeds():
    calls = []

    def fn(model):
        calls.append(model)
        if len(calls) < 3:
            raise Err(503)
        return "ok"

    assert llm._with_fallback(fn) == "ok" and calls == ["old-model"] * 3


def test_404_switches_to_discovered_model():
    def fn(model):
        if model == "old-model":
            raise Err(404)
        return model

    assert llm._with_fallback(fn) == "new-model"


def test_persistent_503_gives_friendly_busy_error():
    def fn(model):
        raise Err(503)

    with pytest.raises(llm.LLMError) as e:
        llm._with_fallback(fn)
    assert e.value.busy and "busy" in str(e.value)


def test_bad_key_message():
    def fn(model):
        raise Err(403)

    with pytest.raises(llm.LLMError, match="GEMINI_API_KEY"):
        llm._with_fallback(fn)


def test_connection_drop_is_retried():
    import httpx

    calls = []

    def fn(model):
        calls.append(model)
        if len(calls) == 1:
            raise httpx.ReadError("dropped")
        return "ok"

    assert llm._with_fallback(fn) == "ok" and len(calls) == 2


def test_answer_without_streaming_returns_all_text(monkeypatch):
    class R:
        text = "Auto configuration sets defaults for you. [01:05] It saves time and effort."

    class Models:
        def generate_content(self, model, contents, config=None):
            return R()

    class C:
        models = Models()

    monkeypatch.setattr(llm, "_client", lambda: C())
    monkeypatch.setattr(settings, "stream_answers", False)
    out = "".join(llm.stream_answer("q", [{"text": "t", "start": 1.0}], [], "sum", voice=False))
    assert out == R.text


def test_stream_read_error_is_not_used_by_default(monkeypatch):
    import httpx

    class Models:
        def generate_content_stream(self, **k):
            raise AssertionError("streaming must be off by default")

        def generate_content(self, model, contents, config=None):
            return type("R", (), {"text": "fine"})()

    monkeypatch.setattr(llm, "_client", lambda: type("C", (), {"models": Models()})())
    assert "".join(llm.stream_answer("q", [], [], "")) == "fine"


def test_answer_model_is_tried_first(monkeypatch):
    used = []

    class Models:
        def generate_content(self, model, contents, config=None):
            used.append((model, config.temperature))
            return type("R", (), {"text": "fine"})()

    monkeypatch.setattr(llm, "_client", lambda: type("C", (), {"models": Models()})())
    monkeypatch.setattr(settings, "gemini_answer_model", "strong-model")
    "".join(llm.stream_answer("q", [], [], ""))
    assert used == [("strong-model", 0.2)]
