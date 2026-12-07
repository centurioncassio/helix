"""Document correction through the API (#52, ADR-0015): trail, rules rerun, 409 and I9."""

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from application.test_process_batch import _seed_orders, _truths
from application.test_reconcile_nfe import AT, DEMO
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from helix.adapters.api.app import create_app
from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import ActionRow, DocumentRow, ExtractionRow, PayableRow
from helix.adapters.extraction.readers import default_readers
from helix.application.process_document import Processor
from helix.application.worker import RetryPolicy, run_once

_ROOT = Path(__file__).resolve().parents[2]
LIMIT = Decimal("1000.00")
MANAGER = {"X-Helix-User": "u-manager"}
REAL_REF = "106b93e7196f2ac"


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    url = f"sqlite:///{tmp_path / 'helix.db'}"
    config = Config(_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(_ROOT / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "head")
    engine = make_engine(url)
    _seed_orders(engine, _truths())
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine: Engine, tmp_path: Path) -> TestClient:
    app = create_app(engine, tmp_path / "files", limit_provider=lambda: LIMIT)
    return TestClient(app, raise_server_exceptions=False)


def _work(engine: Engine, tmp_path: Path) -> str | None:
    processor = Processor(engine, tmp_path / "files", default_readers(), LIMIT)
    doc = run_once(engine, "w1", processor.step(), AT, RetryPolicy())
    return None if doc is None else doc.state.value


def _nfe_in_exception(client: TestClient, engine: Engine, tmp_path: Path) -> str:
    """Clean NF-e whose order reference was mangled: C01 sends it to EXCEPTION."""
    data = (DEMO / "nfe" / "nfe_0004.xml").read_bytes()
    bad = data.replace(f"<xPed>{REAL_REF}</xPed>".encode(), b"<xPed>fffffffffffffff</xPed>")
    assert bad != data
    r = client.post("/api/v1/documents", files={"file": ("n.xml", bad)}, data={"kind": "nfe"})
    doc_id: str = r.json()["document_id"]
    assert _work(engine, tmp_path) == "exception"
    return doc_id


def _correct(client: TestClient, doc_id: str, fields: dict[str, Any]) -> Any:
    return client.post(
        f"/api/v1/documents/{doc_id}/correct", headers=MANAGER, json={"fields": fields}
    )


def test_correction_records_before_after_reruns_rules_and_blocks_self_approval_i9(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    doc_id = _nfe_in_exception(client, engine, tmp_path)
    r = _correct(client, doc_id, {"order_reference": REAL_REF})
    assert r.status_code == 200 and r.json()["state"] == "extracted"
    assert r.json()["findings"] == []
    with Session(engine) as s:
        act = s.scalars(select(ActionRow).where(ActionRow.kind == "correct")).one()
        versions = s.execute(
            select(ExtractionRow.version, ExtractionRow.source, ExtractionRow.created_by)
            .where(ExtractionRow.document_id == doc_id)
            .order_by(ExtractionRow.version)
        ).all()
    assert (act.user_id, act.from_state, act.to_state) == ("u-manager", "exception", "extracted")
    assert act.before["order_reference"] == "fffffffffffffff"
    assert act.after["order_reference"] == REAL_REF
    assert [tuple(v) for v in versions] == [(1, "parser", None), (2, "human", "u-manager")]

    assert _work(engine, tmp_path) == "reconciled"  # rules rerun on the latest extraction
    with Session(engine) as s:
        payable = s.scalars(select(PayableRow).where(PayableRow.nfe_id == doc_id)).one()
    assert payable.corrected_by == ["u-manager"]
    boleto = (DEMO / "boleto" / "boleto_0000.pdf").read_bytes()  # its boleto arrives
    client.post("/api/v1/documents", files={"file": ("b.pdf", boleto)}, data={"kind": "boleto"})
    assert _work(engine, tmp_path) == "reconciled"
    with Session(engine) as s:  # 123.23 <= limit, but a correction always needs a human (I7)
        assert s.get_one(PayableRow, payable.id).state == "awaiting_approval"
    r = client.post(f"/api/v1/payables/{payable.id}/approve", headers=MANAGER)
    assert r.status_code == 422 and "I9" in r.json()["detail"]
    other = {"X-Helix-User": "u-analyst-2"}
    r = client.post(f"/api/v1/payables/{payable.id}/approve", headers=other)
    assert r.status_code == 200 and r.json()["state"] == "approved"


def test_correction_outside_exception_is_409(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    doc_id = _nfe_in_exception(client, engine, tmp_path)
    assert _correct(client, doc_id, {"order_reference": REAL_REF}).status_code == 200
    r = _correct(client, doc_id, {"order_reference": REAL_REF})
    assert r.status_code == 409
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "illegal-transition"
    with Session(engine) as s:
        assert s.scalar(select(ActionRow.id).where(ActionRow.kind == "correct").offset(1)) is None


def test_invalid_corrected_fields_are_422_and_change_nothing(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    doc_id = _nfe_in_exception(client, engine, tmp_path)
    r = _correct(client, doc_id, {"total": "cem"})
    assert r.status_code == 422 and r.json()["code"] == "invariant-violation"
    with Session(engine) as s:
        assert s.get_one(DocumentRow, doc_id).state == "exception"
        assert len(s.scalars(select(ExtractionRow)).all()) == 1
    assert _correct(client, "nope", {"total": "1.00"}).status_code == 404


def _scanned_in_exception(client: TestClient, engine: Engine, tmp_path: Path, n: str) -> str:
    pdf = (DEMO / "escaneado" / f"danfe_escaneado_{n}.pdf").read_bytes()
    r = client.post("/api/v1/documents", files={"file": ("d.pdf", pdf)}, data={"kind": "nfe"})
    doc_id: str = r.json()["document_id"]
    assert _work(engine, tmp_path) == "exception"
    return doc_id


def test_danfe_correction_without_installments_is_refused_and_changes_nothing(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    doc_id = _scanned_in_exception(client, engine, tmp_path, "0006")
    r = _correct(client, doc_id, {"installments": []})
    assert r.status_code == 422 and r.json()["code"] == "invariant-violation"
    with Session(engine) as s:
        assert s.get_one(DocumentRow, doc_id).state == "exception"
        assert len(s.scalars(select(ExtractionRow)).all()) == 1


def test_xml_correction_without_installments_is_still_accepted(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    doc_id = _nfe_in_exception(client, engine, tmp_path)
    r = _correct(client, doc_id, {"order_reference": REAL_REF, "installments": []})
    assert r.status_code == 200


def test_scanned_confirmed_then_the_xml_of_the_same_nfe_is_c03_without_new_payable(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    doc_id = _scanned_in_exception(client, engine, tmp_path, "0006")
    read = client.get(f"/api/v1/documents/{doc_id}").json()["extracted_fields"]
    assert _correct(client, doc_id, {"installments": read["installments"]}).status_code == 200
    assert _work(engine, tmp_path) == "reconciled"
    before = client.get("/api/v1/payables").json()
    assert before
    xml = (DEMO / "nfe" / "nfe_0006.xml").read_bytes()
    r = client.post("/api/v1/documents", files={"file": ("n.xml", xml)}, data={"kind": "nfe"})
    xml_id = r.json()["document_id"]
    assert _work(engine, tmp_path) == "exception"
    findings = client.get(f"/api/v1/documents/{xml_id}").json()["findings"]
    assert [f["code"] for f in findings] == ["C03"]
    assert client.get("/api/v1/payables").json() == before
