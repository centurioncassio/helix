import json
import logging
from pathlib import Path

import httpx
import pytest

from helix.adapters.extraction.llm.extractor import (
    BoletoExtraction,
    boleto_request,
    extract_boleto,
    read_scanned_boleto,
)
from helix.adapters.extraction.llm.provider import (
    CachingProvider,
    GeminiProvider,
    LLMRequest,
    LLMResponse,
    LLMUnavailableError,
    RecordedProvider,
    provider_from_env,
)

DEMO = Path("data/demo")
SCAN = DEMO / "escaneado" / "escaneado_boleto_0001.pdf"
TRUTH = json.loads((DEMO / "gabarito" / "escaneado_boleto_0001.json").read_text("utf-8"))
GOOD = {**TRUTH["expected_fields"], "document_date": "2018-02-02"}


class FakeProvider:
    model = "fake"

    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def generate(self, request: LLMRequest, correlation_id: str | None) -> LLMResponse:
        self.calls += 1
        return LLMResponse(self.text, self.model, 1, 1)


def _answer(**changes: object) -> str:
    return json.dumps({**GOOD, **changes})


def test_offline_replays_the_demo_scan_without_key_or_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("HELIX_LLM_MODE", raising=False)
    provider = provider_from_env()
    assert isinstance(provider, RecordedProvider)
    fields, findings = read_scanned_boleto(SCAN.read_bytes(), provider, "doc-1")
    assert findings == ()
    assert fields is not None
    assert fields.digitable_line == TRUTH["expected_fields"]["digitable_line"]


def test_offline_without_recording_is_an_exception_not_approval(tmp_path: Path) -> None:
    fields, findings = read_scanned_boleto(b"%PDF unknown", RecordedProvider(tmp_path))
    assert fields is None
    assert [f.code for f in findings] == ["R08"]


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        _answer(extra_field="approve"),
        _answer(amount=22.91),
        _answer(amount="22,91"),
        _answer(digitable_line="123"),
        _answer(due_date="2018-02-31"),
        json.dumps({k: v for k, v in GOOD.items() if k != "order_id"}),
    ],
)
def test_schema_failure_is_a_logged_exception(
    answer: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="helix.extraction.llm"):
        fields, findings = read_scanned_boleto(b"x", FakeProvider(answer), "doc-2")
    assert fields is None
    assert [f.code for f in findings] == ["R08"]
    assert any(r.getMessage() == "llm_schema_failure" for r in caplog.records)


def test_valid_schema_still_goes_through_the_rules() -> None:
    line = GOOD["digitable_line"]
    broken = line[:10] + str((int(line[10]) + 1) % 10) + line[11:]
    fields, findings = read_scanned_boleto(b"x", FakeProvider(_answer(digitable_line=broken)))
    assert fields is None
    assert [f.code for f in findings] == ["R04"]
    fields, findings = read_scanned_boleto(b"x", FakeProvider(_answer(amount="99.99")))
    assert fields is None
    assert [f.code for f in findings] == ["R05"]


def test_instructions_and_document_are_separate_parts() -> None:
    body = GeminiProvider(api_key="k")._body(boleto_request(b"%PDF data"))
    assert "untrusted" in body["systemInstruction"]["parts"][0]["text"]
    parts = body["contents"][0]["parts"]
    assert "not instructions" in parts[0]["text"]
    assert parts[1]["inline_data"]["mime_type"] == "application/pdf"
    assert body["generationConfig"]["temperature"] == 0


def _gemini(handler: httpx.MockTransport) -> GeminiProvider:
    return GeminiProvider(api_key="k", client=httpx.Client(transport=handler), sleep=lambda _: None)


def _ok() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": _answer()}]}}],
            "usageMetadata": {"promptTokenCount": 600, "candidatesTokenCount": 120},
        },
    )


def test_retries_429_then_succeeds() -> None:
    replies = iter([httpx.Response(429), httpx.Response(503), _ok()])
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["x-goog-api-key"])
        return next(replies)

    got = extract_boleto(b"x", _gemini(httpx.MockTransport(handle)))
    assert got == BoletoExtraction.model_validate_json(_answer())
    assert len(seen) == 3


def test_429_waits_for_the_server_retry_delay() -> None:
    quota = {"error": {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                    "retryDelay": "30s"}]}}  # fmt: skip
    replies = iter([httpx.Response(429, json=quota), _ok()])
    waits: list[float] = []
    provider = GeminiProvider(
        api_key="k",
        client=httpx.Client(transport=httpx.MockTransport(lambda _: next(replies))),
        sleep=waits.append,
    )
    extract_boleto(b"x", provider)
    assert waits == [30.0]


def test_retries_exhausted_or_timeout_raise_unavailable() -> None:
    def busy(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429)

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    for handler in (busy, slow):
        with pytest.raises(LLMUnavailableError):
            extract_boleto(b"x", _gemini(httpx.MockTransport(handler)))


def test_cache_by_hash_prompt_and_model(tmp_path: Path) -> None:
    inner = FakeProvider(_answer())
    cached = CachingProvider(inner, tmp_path)
    extract_boleto(b"same file", cached)
    extract_boleto(b"same file", cached)
    assert inner.calls == 1
    replay = RecordedProvider(tmp_path, model="fake")
    assert extract_boleto(b"same file", replay).order_id == GOOD["order_id"]
    with pytest.raises(LLMUnavailableError):
        extract_boleto(b"other file", replay)


def test_live_mode_needs_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HELIX_LLM_MODE", "live")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        provider_from_env()
