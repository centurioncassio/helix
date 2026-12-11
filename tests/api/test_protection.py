"""API ready for the browser (#113): original file, write-body limit, upload quota, headers."""

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from application.test_reconcile_nfe import DEMO
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from helix.adapters.api.app import API_CSP, MAX_WRITE_BODY, create_app
from helix.adapters.db.engine import make_engine
from helix.settings import UPLOAD_LIMIT_ENV, UPLOAD_WINDOW_ENV, upload_limit, upload_window_seconds

_ROOT = Path(__file__).resolve().parents[2]
_HDR = {"X-Helix-User": "u-manager"}
_PAYABLE = "/api/v1/payables/nope"


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    url = f"sqlite:///{tmp_path / 'helix.db'}"
    config = Config(_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(_ROOT / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "head")
    engine = make_engine(url)
    yield engine
    engine.dispose()


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _client(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: int = 1000
) -> TestClient:
    monkeypatch.setenv(UPLOAD_LIMIT_ENV, str(limit))
    return TestClient(
        create_app(engine, tmp_path / "files", limit_provider=lambda: Decimal("1000.00")),
        raise_server_exceptions=False,
    )


def _send(client: TestClient, content: bytes, kind: str = "nfe", **headers: str) -> Any:
    return client.post(
        "/api/v1/documents",
        files={"file": ("n", content)},
        data={"kind": kind},
        headers=headers,
    )


def _assert_inert(r: Any) -> None:
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-security-policy"] == API_CSP
    assert r.headers["content-disposition"].startswith("inline; filename=")


def test_xml_original_is_served_as_text_never_as_markup(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(engine, tmp_path, monkeypatch)
    xml = (
        b'<?xml version="1.0"?><nfeProc xmlns:h="http://www.w3.org/1999/xhtml">'
        b"<h:script>alert(document.cookie)</h:script></nfeProc>"
    )
    doc_id = _send(client, xml).json()["document_id"]
    r = client.get(f"/api/v1/documents/{doc_id}/file")
    assert r.status_code == 200 and r.content == xml
    assert r.headers["content-type"].startswith("text/plain")
    assert r.headers["content-disposition"] == f'inline; filename="{doc_id}"'
    _assert_inert(r)


def test_pdf_original_is_served_byte_for_byte_and_inert(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(engine, tmp_path, monkeypatch)
    pdf = (DEMO / "boleto" / "boleto_0000.pdf").read_bytes() + b"\n% /JS (app.alert(1))\n"
    doc_id = _send(client, pdf, "boleto").json()["document_id"]
    r = client.get(f"/api/v1/documents/{doc_id}/file")
    assert r.status_code == 200 and r.content == pdf
    assert r.headers["content-type"] == "application/pdf"
    _assert_inert(r)


def test_file_of_unknown_document_is_404_problem(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = _client(engine, tmp_path, monkeypatch).get("/api/v1/documents/nope/file")
    assert r.status_code == 404 and r.json()["code"] == "not-found"


def test_upload_quota_is_global_and_ignores_user_cookie_and_forwarded_for(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _Clock()
    monkeypatch.setenv(UPLOAD_LIMIT_ENV, "3")
    monkeypatch.setenv(UPLOAD_WINDOW_ENV, "60")
    client = TestClient(
        create_app(engine, tmp_path / "files", clock=clock), raise_server_exceptions=False
    )
    assert _send(client, b"MZ\x90 not a document").status_code == 415  # a refused file counts too
    assert _send(client, b"<a>1</a>", **{"X-Helix-User": "u-manager"}).status_code == 201
    assert _send(client, b"<a>2</a>", **{"X-Forwarded-For": "203.0.113.7"}).status_code == 201
    other = TestClient(client.app, cookies={"session": "fresh"}, raise_server_exceptions=False)
    refused = _send(
        other, b"<a>3</a>", **{"X-Helix-User": "u-analyst-1", "X-Forwarded-For": "1.1.1.1"}
    )
    assert refused.status_code == 429 and refused.json()["code"] == "upload-rate-limited"
    assert refused.headers["content-type"].startswith("application/problem+json")
    assert refused.headers["retry-after"] == "60"
    clock.now += 59
    assert _send(client, b"<a>3</a>").status_code == 429
    clock.now += 1
    assert _send(client, b"<a>3</a>").status_code == 201


def test_only_uploads_use_the_quota(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(engine, tmp_path, monkeypatch, limit=0)
    assert client.get("/api/v1/exceptions").status_code == 200
    assert _send(client, b"<a>1</a>").status_code == 429


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/documents/nope/reject",
        "/api/v1/documents/nope/correct",
        f"{_PAYABLE}/approve",
        f"{_PAYABLE}/refuse",
        "/api/v1/erp-sim/payables/nope",
    ],
)
def test_oversize_body_is_413_on_every_write_route(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    client = _client(engine, tmp_path, monkeypatch)
    declared = client.post(path, headers=_HDR, content=b"x" * (MAX_WRITE_BODY + 1))
    assert declared.status_code == 413 and declared.json()["code"] == "payload-too-large"
    streamed = client.post(
        path, headers=_HDR, content=(b"x" * 1024 for _ in range(MAX_WRITE_BODY // 1024 + 2))
    )
    assert streamed.status_code == 413 and streamed.json()["code"] == "payload-too-large"
    within = client.post(path, headers=_HDR, json={"reason": "r", "fields": {"a": "b"}})
    assert within.status_code != 413


def test_security_headers_on_api_and_docs_without_csp_on_docs(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(engine, tmp_path, monkeypatch)
    api = client.get("/api/v1/exceptions")
    assert api.headers["content-security-policy"] == API_CSP
    for r in (api, client.get("/docs"), client.get("/openapi.json")):
        assert r.status_code == 200
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["x-frame-options"] == "SAMEORIGIN"
        assert "max-age" in r.headers["strict-transport-security"]
    assert "content-security-policy" not in client.get("/docs").headers


def test_quota_settings_are_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(UPLOAD_LIMIT_ENV, raising=False)
    monkeypatch.delenv(UPLOAD_WINDOW_ENV, raising=False)
    assert (upload_limit(), upload_window_seconds()) == (20, 3600)
    monkeypatch.setenv(UPLOAD_LIMIT_ENV, "-1")
    with pytest.raises(ValueError):
        upload_limit()
    monkeypatch.setenv(UPLOAD_WINDOW_ENV, "0")
    with pytest.raises(ValueError):
        upload_window_seconds()
