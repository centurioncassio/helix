import asyncio
import json
import logging
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from application.test_approval import _clean_outcome, _ready
from application.test_reconcile_nfe import AT, DEMO
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from starlette.types import Message

import helix.adapters.api.app as api
from helix.adapters.api.app import MAX_UPLOAD_BODY, UploadSizeLimit, create_app
from helix.adapters.api.openapi import SPEC_PATH, render
from helix.adapters.api.users import DEMO_USERS
from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import ActionRow, DocumentRow, PayableRow
from helix.adapters.db.queue import StepResult
from helix.application.approval import auto_decide_payable, persist_payables
from helix.application.human_actions import approve_payable
from helix.application.reconcile_nfe import NfeOutcome
from helix.domain.document import Document, DocumentState
from helix.domain.errors import InvariantViolationError
from helix.domain.payable import Payable, PayableState
from helix.logging import JsonFormatter
from helix.settings import UPLOAD_LIMIT_ENV

_ROOT = Path(__file__).resolve().parents[2]
_HDR = {"X-Helix-User": "u-manager"}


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


@pytest.fixture
def app(engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv(UPLOAD_LIMIT_ENV, "100000")  # the quota has its own tests
    return create_app(engine, tmp_path / "files", limit_provider=lambda: Decimal("1000.00"))


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _xml() -> bytes:
    return sorted((DEMO / "nfe").glob("*.xml"))[0].read_bytes()


def _upload(client: TestClient, content: bytes, kind: str = "nfe") -> Any:
    return client.post(
        "/api/v1/documents", files={"file": ("nota.xml", content)}, data={"kind": kind}
    )


def _awaiting(engine: Engine) -> str:
    p = _ready(engine, Decimal("5000.00"))
    auto_decide_payable(engine, p.id, Decimal("1000.00"), AT)
    return p.id


def _is_problem(r: Any, status: int) -> dict[str, Any]:
    assert r.status_code == status
    assert r.headers["content-type"].startswith("application/problem+json")
    body: dict[str, Any] = r.json()
    assert body["status"] == status and body["type"].startswith("urn:helix:problem:")
    return body


def test_spec_file_matches_code() -> None:
    assert SPEC_PATH.read_text(encoding="utf-8") == render()


def test_upload_then_resend_returns_original_i1(client: TestClient) -> None:
    first = _upload(client, _xml())
    assert first.status_code == 201
    again = _upload(client, _xml())
    assert again.status_code == 200 and again.json()["resent"] is True
    assert again.json()["document_id"] == first.json()["document_id"]
    doc = client.get(first.headers["location"])
    assert doc.status_code == 200 and doc.json()["state"] == "received"


def test_upload_refusal_is_problem_details(client: TestClient) -> None:
    body = _is_problem(_upload(client, b"MZ\x90\x00binary"), 415)
    assert body["code"] == "unsupported-media-type"


def test_declared_oversize_is_refused_before_reading(client: TestClient) -> None:
    r = client.post(
        "/api/v1/documents",
        content=b"x",
        headers={"content-length": str(MAX_UPLOAD_BODY + 1), "content-type": "multipart/form-data"},
    )
    assert _is_problem(r, 413)["code"] == "payload-too-large"


def test_streamed_oversize_is_cut_while_receiving(app: FastAPI) -> None:
    """No Content-Length: the body is cut at the limit, not buffered whole (review of #48)."""
    chunk = 1024 * 1024
    total_chunks = 50  # 50 MB offered
    pulled = 0
    delivered = 0

    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="big.xml"\r\n\r\n'

    async def receive() -> dict[str, Any]:
        nonlocal pulled, delivered
        pulled += 1
        body = head if pulled == 1 else b"a" * chunk
        delivered += len(body)
        return {"type": "http.request", "body": body, "more_body": pulled < total_chunks}

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    boundary = "b"
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/documents",
        "raw_path": b"/api/v1/documents",
        "query_string": b"",
        "root_path": "",
        "scheme": "http",
        "server": ("test", 80),
        "client": ("test", 1),
        "http_version": "1.1",
        "headers": [(b"content-type", f"multipart/form-data; boundary={boundary}".encode())],
    }
    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    assert status == 413
    assert delivered <= MAX_UPLOAD_BODY + chunk
    assert pulled < total_chunks


def test_size_limit_ignores_other_routes() -> None:
    called: list[str] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        called.append(scope["path"])

    scope = {"type": "http", "method": "GET", "path": "/x"}
    asyncio.run(UploadSizeLimit(inner, limit=1)(scope, None, None))  # type: ignore[arg-type]
    assert called == ["/x"]


def test_internal_error_has_no_stack_trace_t14(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_: object, **__: object) -> None:
        raise RuntimeError("secret-internal-path /srv/helix.db")

    monkeypatch.setattr(api, "list_payables", boom)
    r = client.get("/api/v1/payables")
    body = _is_problem(r, 500)
    assert "Traceback" not in r.text and "secret" not in r.text and "RuntimeError" not in r.text
    assert body["code"] == "internal-error"


def test_approve_is_idempotent_by_key(client: TestClient, engine: Engine) -> None:
    pid = _awaiting(engine)
    hdr = {**_HDR, "Idempotency-Key": "k-1"}
    first = client.post(f"/api/v1/payables/{pid}/approve", headers=hdr)
    again = client.post(f"/api/v1/payables/{pid}/approve", headers=hdr)
    assert first.status_code == again.status_code == 200
    assert first.json() == again.json() and first.json()["state"] == "approved"
    with Session(engine) as s:
        kinds = s.scalars(select(ActionRow.kind).where(ActionRow.entity_id == pid)).all()
    assert kinds.count("approve") == 1
    other = client.post(
        f"/api/v1/payables/{pid}/approve", headers={**_HDR, "Idempotency-Key": "k-2"}
    )
    assert _is_problem(other, 409)["code"] == "illegal-transition"
    reused = client.post(
        f"/api/v1/payables/{pid}/refuse", headers=hdr, json={"reason": "duplicado"}
    )
    assert _is_problem(reused, 422)["code"] == "idempotency-key-reused"


def test_refuse_requires_reason_and_user(client: TestClient, engine: Engine) -> None:
    pid = _awaiting(engine)
    _is_problem(
        client.post(f"/api/v1/payables/{pid}/refuse", headers=_HDR, json={"reason": ""}), 422
    )
    _is_problem(client.post(f"/api/v1/payables/{pid}/refuse", json={"reason": "x"}), 422)
    ok = client.post(f"/api/v1/payables/{pid}/refuse", headers=_HDR, json={"reason": "valor"})
    assert ok.status_code == 200 and ok.json()["state"] == "refused"
    assert client.get("/api/v1/payables", params={"state": "refused"}).json()[0]["id"] == pid


def test_domain_rule_violation_is_422(client: TestClient, engine: Engine) -> None:
    pid = _awaiting(engine)
    # T9: a role sent by the client is ignored; the registry says u-analyst-1 is an analyst.
    analyst = {"X-Helix-User": "u-analyst-1", "X-Helix-Role": "manager"}
    body = _is_problem(client.post(f"/api/v1/payables/{pid}/approve", headers=analyst), 422)
    assert body["code"] == "invariant-violation"


def test_exception_queue_and_reject(client: TestClient, engine: Engine) -> None:
    doc_id = _upload(client, _xml()).json()["document_id"]
    with Session(engine) as s, s.begin():
        row = s.get_one(DocumentRow, doc_id)
        row.state = DocumentState.EXCEPTION.value
        row.findings = [{"code": "R01", "severity": "error", "reason": "x"}]
    queue = client.get("/api/v1/exceptions").json()
    assert [d["id"] for d in queue] == [doc_id] and queue[0]["findings"][0]["code"] == "R01"
    r = client.post(f"/api/v1/documents/{doc_id}/reject", headers=_HDR, json={"reason": "falsa"})
    assert r.status_code == 200 and r.json()["state"] == "rejected"
    assert client.get("/api/v1/exceptions").json() == []
    _is_problem(client.get("/api/v1/documents/nope"), 404)


def test_contract_against_committed_spec(app: FastAPI) -> None:
    """Every operation, with schema-generated inputs, answers within the committed spec."""
    import schemathesis
    from hypothesis import HealthCheck, given, settings
    from schemathesis.core.result import Ok
    from schemathesis.specs.openapi.checks import positive_data_acceptance

    schema = schemathesis.openapi.from_path(SPEC_PATH)
    schema.app = app
    schema.raise_app_exceptions = False
    checked = 0
    for result in schema.get_all_operations():
        assert isinstance(result, Ok)
        operation = result.ok()

        @settings(max_examples=15, deadline=None, suppress_health_check=list(HealthCheck))
        @given(case=operation.as_strategy())
        def run(case: Any) -> None:
            # Arbitrary bytes are legitimately refused (415/413): not a contract breach.
            case.call_and_validate(excluded_checks=[positive_data_acceptance])

        run()
        checked += 1
    paths = json.loads(SPEC_PATH.read_text(encoding="utf-8"))["paths"]
    assert checked == sum(len(ops) for ops in paths.values())


class _Capture(logging.Handler):
    """Format at emit time, like the real handler, so the request id is still bound."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.lines: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(json.loads(self.format(record)))


def test_correlation_id_from_api_to_worker_logs(engine: Engine, tmp_path: Path) -> None:
    from helix.application.worker import RetryPolicy, run_once

    client = TestClient(create_app(engine, tmp_path / "store"))
    capture = _Capture()
    logging.getLogger("helix").addHandler(capture)
    xml = sorted((DEMO / "nfe").glob("*.xml"))[0].read_bytes()
    r = client.post(
        "/api/v1/documents",
        files={"file": ("n.xml", xml, "application/xml")},
        data={"kind": "nfe"},
        headers={"X-Correlation-ID": "req-abc.123"},
    )
    assert r.status_code == 201
    assert r.headers["X-Correlation-ID"] == "req-abc.123"
    doc_id = r.json()["document_id"]

    def extract(d: Document, n: datetime) -> StepResult:
        t = d.extraction_succeeded(n)
        return StepResult(t.entity, (t.action,))

    run_once(engine, "w1", extract, AT, RetryPolicy())
    logging.getLogger("helix").removeHandler(capture)
    lines = capture.lines
    assert {"http_request", "document_received"} <= {entry["event"] for entry in lines}
    http_line = next(e for e in lines if e["event"] == "http_request")
    received = next(e for e in lines if e["event"] == "document_received")
    assert http_line["correlation_id"] == received["request_id"] == "req-abc.123"
    assert received["correlation_id"] == doc_id
    step = next(e for e in lines if e["event"] == "document_step")
    assert step["correlation_id"] == doc_id
    with Session(engine) as s:
        assert doc_id in s.scalars(select(ActionRow.correlation_id)).all()


def test_invalid_correlation_header_is_replaced(engine: Engine, tmp_path: Path) -> None:
    client = TestClient(create_app(engine, tmp_path / "store"))
    r = client.get("/api/v1/exceptions", headers={"X-Correlation-ID": "bad id\x7f;drop"})
    assert r.headers["X-Correlation-ID"] != "bad id\x7f;drop"
    assert len(r.headers["X-Correlation-ID"]) == 36


def test_unknown_user_is_401(client: TestClient, engine: Engine) -> None:
    pid = _awaiting(engine)
    r = client.post(f"/api/v1/payables/{pid}/approve", headers={"X-Helix-User": "intruso"})
    assert _is_problem(r, 401)["code"] == "unknown-user"
    assert client.get(f"/api/v1/payables/{pid}").json()["state"] == "awaiting_approval"


def test_idempotency_key_is_scoped_per_user(client: TestClient, engine: Engine) -> None:
    pid = _awaiting(engine)
    reason = {"reason": "valor"}
    manager = {"X-Helix-User": "u-manager", "Idempotency-Key": "k-1"}
    analyst = {"X-Helix-User": "u-analyst-1", "Idempotency-Key": "k-1"}
    assert client.post(f"/api/v1/payables/{pid}/refuse", headers=manager, json=reason).is_success
    # Same key, other user: runs on its own (payable already refused), no replay of the stored 200.
    r = client.post(f"/api/v1/payables/{pid}/refuse", headers=analyst, json=reason)
    assert _is_problem(r, 409)["code"] == "illegal-transition"


def test_reject_without_reason_is_refused_i10(client: TestClient, engine: Engine) -> None:
    doc_id = _upload(client, _xml()).json()["document_id"]
    with Session(engine) as s, s.begin():
        s.get_one(DocumentRow, doc_id).state = DocumentState.EXCEPTION.value
    for body in ({"reason": ""}, {}):
        r = client.post(f"/api/v1/documents/{doc_id}/reject", headers=_HDR, json=body)
        _is_problem(r, 422)
    assert client.get(f"/api/v1/documents/{doc_id}").json()["state"] == "exception"


def _corrected_by(engine: Engine, user_id: str, amount: Decimal) -> str:
    """NF-e in exception corrected by `user_id`, reconciled; its payable awaits a human."""
    outcome, _ = _clean_outcome()
    exception = replace(outcome.document, state=DocumentState.EXCEPTION)
    fix = exception.correct(DEMO_USERS[user_id], {"total": "0"}, {"total": "1"}, AT).entity
    reconciled = fix.validation_passed(AT).entity.reconciled(AT).entity
    first = outcome.payables[0]
    born = Payable.from_installment(
        first.id,
        reconciled,
        first.supplier_cnpj,
        first.order_id,
        replace(first.installment, amount=amount),
        AT,
    )
    persist_payables(engine, NfeOutcome(reconciled, (born.entity,), (born.action,)))
    with Session(engine) as s, s.begin():  # boleto matching is #20: force READY as _ready does
        s.get_one(PayableRow, first.id).state = PayableState.READY.value
    limit = Decimal("1000.00")
    assert auto_decide_payable(engine, first.id, limit, AT).state is PayableState.AWAITING_APPROVAL
    return first.id


def test_manager_cannot_approve_what_they_corrected_i9(client: TestClient, engine: Engine) -> None:
    pid = _corrected_by(engine, "u-manager", Decimal("50.00"))
    manager = DEMO_USERS["u-manager"]
    with pytest.raises(InvariantViolationError, match="I9"):
        approve_payable(engine, pid, manager, Decimal("1000.00"), AT)
    r = client.post(f"/api/v1/payables/{pid}/approve", headers=_HDR)
    assert _is_problem(r, 422)["code"] == "invariant-violation"
    ok = client.post(f"/api/v1/payables/{pid}/approve", headers={"X-Helix-User": "u-analyst-2"})
    assert ok.status_code == 200 and ok.json()["state"] == "approved"


def test_app_startup_emits_json_line_on_stdout(
    engine: Engine, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    client = TestClient(create_app(engine, tmp_path / "store"))
    client.get("/api/v1/exceptions", headers={"X-Correlation-ID": "stdout-1"})
    line = next(ln for ln in capsys.readouterr().out.splitlines() if "http_request" in ln)
    entry = json.loads(line)
    assert (entry["event"], entry["correlation_id"], entry["status"]) == (
        "http_request",
        "stdout-1",
        200,
    )


def _approved(engine: Engine) -> str:
    p = _ready(engine, Decimal("100.00"))
    auto_decide_payable(engine, p.id, Decimal("1000.00"), AT)
    return p.id


def test_erp_sim_resend_with_same_key_leaves_zero_duplicates(
    client: TestClient, engine: Engine
) -> None:
    pid = _approved(engine)
    hdr = {**_HDR, "Idempotency-Key": "erp-1"}
    first = client.post(f"/api/v1/erp-sim/payables/{pid}", headers=hdr)
    again = client.post(f"/api/v1/erp-sim/payables/{pid}", headers=hdr)
    assert first.status_code == again.status_code == 200
    assert first.json() == again.json() and first.json()["state"] == "exported"
    held = client.get("/api/v1/erp-sim/payables").json()
    assert [p["id"] for p in held] == [pid]
    with Session(engine) as s:
        kinds = s.scalars(select(ActionRow.to_state).where(ActionRow.entity_id == pid)).all()
    assert kinds.count("exported") == 1
    other = client.post(
        f"/api/v1/erp-sim/payables/{pid}", headers={**_HDR, "Idempotency-Key": "erp-2"}
    )
    assert _is_problem(other, 409)["code"] == "illegal-transition"
    assert len(client.get("/api/v1/erp-sim/payables").json()) == 1


def test_erp_sim_refuses_unapproved_and_unknown(client: TestClient, engine: Engine) -> None:
    pid = _awaiting(engine)
    assert _is_problem(client.post(f"/api/v1/erp-sim/payables/{pid}", headers=_HDR), 409)
    assert _is_problem(client.post("/api/v1/erp-sim/payables/nope", headers=_HDR), 404)


def test_csv_export_neutralizes_formula_cells_t12(client: TestClient, engine: Engine) -> None:
    pid = _approved(engine)
    with Session(engine) as s, s.begin():
        s.get_one(PayableRow, pid).supplier_cnpj = '=HYPERLINK("http://evil","x")'
        s.get_one(PayableRow, pid).order_id = "@cmd"
    r = client.get("/api/v1/exports/payables.csv", headers=_HDR)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "'=HYPERLINK(" in r.text and "'@cmd" in r.text
    assert ",=HYPERLINK" not in r.text and ",@cmd" not in r.text
    assert pid in r.text


def test_csv_neutralize_covers_all_prefixes() -> None:
    from helix.adapters.export.payables_csv import neutralize

    for c in ("=1", "+1", "-1", "@a", "\tx", "\rx"):
        assert neutralize(c) == "'" + c
    assert neutralize("abc") == "abc"


def test_summary_counts_documents_and_payables(client: TestClient, engine: Engine) -> None:
    empty = client.get("/api/v1/summary").json()
    assert empty == {
        "documents_total": 0,
        "documents_reconciled_direct": 0,
        "documents_corrected": 0,
        "documents_rejected": 0,
        "exceptions_open": 0,
        "payables_awaiting_approval": 0,
        "payables_awaiting_approval_amount": "0",
        "payables_scheduled": 0,
        "payables_scheduled_amount": "0",
    }
    _awaiting(engine)
    assert _upload(client, _xml()).status_code == 201
    r = client.get("/api/v1/summary").json()
    assert r["documents_total"] == 1 and r["documents_reconciled_direct"] == 0
    assert r["payables_awaiting_approval"] == 1
    assert r["payables_awaiting_approval_amount"] == "5000.00"
    assert r["payables_scheduled"] == 0


def test_finding_carries_the_business_motive_in_portuguese(
    client: TestClient, engine: Engine
) -> None:
    doc_id = _upload(client, _xml()).json()["document_id"]
    with Session(engine) as s, s.begin():
        row = s.get(DocumentRow, doc_id)
        assert row is not None
        row.state = "exception"
        row.findings = [{"code": "R06", "severity": "error", "reason": "soma dos itens 1 difere"}]
    [finding] = client.get(f"/api/v1/documents/{doc_id}").json()["findings"]
    assert finding["reason"] == "soma dos itens 1 difere"
    assert finding["motive"].startswith("Os valores não fecham")
