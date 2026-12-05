import json
import logging

from helix.logging import JsonFormatter, valid_correlation_id


def _emit(**fields: object) -> dict[str, object]:
    record = logging.LogRecord("helix.t", logging.INFO, "", 0, "evt", None, None)
    record.fields = {"correlation_id": "c1", **fields}
    return json.loads(JsonFormatter().format(record))  # type: ignore[no-any-return]


def test_api_key_never_reaches_the_log() -> None:
    key = "AI" + "zaSy" + "A1234567890abcdefghijklmnopqrstu"
    out = _emit(
        api_key=key, detail=f"falhou com {key}", headers={"Authorization": "Bearer abc.def"}
    )
    text = json.dumps(out)
    assert key not in text
    assert "abc.def" not in text
    assert out["correlation_id"] == "c1"


def test_document_content_is_redacted() -> None:
    assert _emit(content="<xml>dados</xml>")["content"] == "[REDACTED]"


def test_correlation_id_validation() -> None:
    assert valid_correlation_id("abc-1.2_X")
    assert not valid_correlation_id("a b")
    assert not valid_correlation_id("x" * 65)
    assert not valid_correlation_id(None)


def test_redaction_matches_names_exactly_not_substrings() -> None:
    out = _emit(idempotency_key="k-1", content_type="application/xml", api_key="x")
    assert out["idempotency_key"] == "k-1"
    assert out["content_type"] == "application/xml"
    assert out["api_key"] == "[REDACTED]"
