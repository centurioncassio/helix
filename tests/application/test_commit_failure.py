"""#105: an error in the commit of a step is an attempt (I12), never an endless repetition."""

import json
import logging
import sqlite3
import threading
from collections.abc import Iterator
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, event, func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import ActionRow, DocumentRow, ExtractionRow, PayableRow
from helix.adapters.db.queue import PENDING_STATES, LeaseLostError, StepResult, claim
from helix.adapters.extraction.readers import default_readers
from helix.adapters.ingestion.upload import ingest_upload
from helix.application.human_actions import correct_document
from helix.application.process_document import Processor
from helix.application.worker import RetryPolicy, run_once
from helix.domain.audit import Role, User
from helix.domain.document import Document, DocumentKind, DocumentState
from helix.logging import JsonFormatter
from helix.worker import run_loop

from .test_process_batch import _seed_orders, _truths
from .test_reconcile_nfe import AT, DEMO

_ROOT = Path(__file__).resolve().parents[2]
POLICY = RetryPolicy()
REFERENCE = "<xPed>106b93e7196f2ac</xPed>"
CONTENT = "document content"


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    url = f"sqlite:///{tmp_path / 'helix.db'}?timeout=0.05"
    config = Config(_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(_ROOT / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "head")
    engine = make_engine(url)
    _seed_orders(engine, _truths())
    yield engine
    engine.dispose()


@pytest.fixture
def processor(engine: Engine, tmp_path: Path) -> Processor:
    return Processor(engine, tmp_path / "storage", default_readers(), Decimal("1000.00"))


def _upload(processor: Processor, data: bytes, name: str, at: datetime = AT) -> str:
    with Session(processor.engine) as s, s.begin():
        return ingest_upload(s, processor.storage_dir, data, name, DocumentKind.NFE, at).document_id


def _pending(processor: Processor, state: DocumentState) -> str:
    """nfe_0004 waiting for the worker in `state`; its next step reconciles and creates a title."""
    xml = (DEMO / "nfe" / "nfe_0004.xml").read_text("utf-8")
    if state is DocumentState.RECEIVED:
        return _upload(processor, xml.encode(), "target.xml")
    assert state is DocumentState.EXTRACTED
    bad = xml.replace(REFERENCE, "<xPed>fffffffffffffff</xPed>")
    doc_id = _upload(processor, bad.encode(), "target.xml")
    run_once(processor.engine, "w1", processor.step(), AT, POLICY)
    user = User("u-analyst-1", "Ana", Role.ANALYST)
    correct_document(processor.engine, doc_id, user, {"order_reference": REFERENCE[6:-7]}, AT)
    return doc_id


class FailingCommit:
    """Breaks the COMMIT of the target's step, with every row of the step already flushed."""

    def __init__(self, processor: Processor, target: str, error: Exception, times: int) -> None:
        self.processor, self.target, self.error, self.times = processor, target, error, times
        self.armed = False
        event.listen(processor.engine, "commit", self._on_commit)

    def step(self, doc: Document, at: datetime) -> StepResult:
        result = self.processor.process(doc, at)
        if doc.id == self.target and self.times:
            assert result.births and result.document.state is DocumentState.RECONCILED
            self.times -= 1
            self.armed = True
        return result

    def _on_commit(self, conn: Connection) -> None:
        if self.armed:
            self.armed = False
            raise self.error


def _integrity_error() -> IntegrityError:
    cause = sqlite3.IntegrityError("NOT NULL constraint failed")
    return IntegrityError("INSERT INTO payables", {"x": CONTENT}, cause)


def _worker_events(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    records = [r for r in caplog.records if r.name == "helix.worker"]
    return [json.loads(JsonFormatter().format(r)) for r in records]


def _rows(engine: Engine, doc_id: str) -> tuple[DocumentRow, int, int, int]:
    """The document and how many extractions, actions and payables it has."""
    with Session(engine, expire_on_commit=False) as s:
        counts = [
            s.scalar(select(func.count()).where(column == doc_id)) or 0
            for column in (ExtractionRow.document_id, ActionRow.entity_id, PayableRow.nfe_id)
        ]
        return s.get_one(DocumentRow, doc_id), counts[0], counts[1], counts[2]


@pytest.mark.parametrize("state", PENDING_STATES)
def test_commit_error_counts_attempts_then_exception_and_the_next_document_is_processed(
    processor: Processor, caplog: pytest.LogCaptureFixture, state: DocumentState
) -> None:
    engine = processor.engine
    target = _pending(processor, state)
    other = _upload(
        processor, (DEMO / "nfe" / "nfe_0006.xml").read_bytes(), "o.xml", AT + timedelta(seconds=1)
    )
    _, extractions, actions, _ = _rows(engine, target)
    failing = FailingCommit(processor, target, _integrity_error(), times=99)
    caplog.set_level(logging.INFO, logger="helix.worker")
    now = AT
    seen = []
    for _ in range(POLICY.max_attempts):
        doc = run_once(engine, "w1", failing.step, now, POLICY)
        assert doc is not None and doc.id == target
        row, *counts = _rows(engine, target)
        seen.append((row.state, row.attempts))
        assert (row.lease_owner, row.business_key) == (None, None)
        assert counts == [extractions, actions + len(seen), 0]  # only the failure was written
        if row.state == state:
            assert row.next_attempt_at == (now + POLICY.delay(row.attempts)).replace(tzinfo=None)
        now += POLICY.delay(len(seen))
    assert seen == [(state, 1), (state, 2), ("exception", 3)]
    code = "EXTRACTION_FAILED" if state is DocumentState.RECEIVED else "PROCESSING_FAILED"
    reason = "IntegrityError: NOT NULL constraint failed"
    assert row.findings == [{"code": code, "severity": "error", "reason": reason}]

    logged = [e for e in _worker_events(caplog) if e["event"] == "document_step_failed"]
    assert [(e["correlation_id"], e["error"]) for e in logged] == [(target, "IntegrityError")] * 3
    assert CONTENT not in str([r.__dict__ for r in caplog.records])

    following = run_once(engine, "w1", failing.step, now, POLICY)
    assert following is not None
    assert (following.id, following.state) == (other, DocumentState.RECONCILED)
    assert run_once(engine, "w1", failing.step, now + timedelta(days=1), POLICY) is None


@pytest.mark.parametrize("state", PENDING_STATES)
def test_transient_commit_error_is_retried_and_the_document_reconciles_once(
    processor: Processor, state: DocumentState
) -> None:
    target = _pending(processor, state)
    locked = OperationalError("COMMIT", {}, sqlite3.OperationalError("database is locked"))
    failing = FailingCommit(processor, target, locked, times=1)
    first = run_once(processor.engine, "w1", failing.step, AT, POLICY)
    assert first is not None and (first.state, first.attempts) == (state, 1)
    again = run_once(processor.engine, "w1", failing.step, AT + POLICY.delay(1), POLICY)
    assert again is not None and again.state is DocumentState.RECONCILED
    assert _rows(processor.engine, target)[3] == 1


def test_database_locked_even_for_the_failure_keeps_the_worker_alive_and_the_lease_retries(
    processor: Processor, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Nothing can be written while another process holds the lock, so no attempt is counted."""
    engine, stop = processor.engine, threading.Event()
    target = _pending(processor, DocumentState.RECEIVED)
    blocker = sqlite3.connect(tmp_path / "helix.db", isolation_level=None)
    caplog.set_level(logging.INFO, logger="helix.worker")
    cycles = iter([AT, AT + POLICY.lease])
    calls: list[str] = []

    def clock() -> datetime:
        if calls:
            blocker.execute("ROLLBACK")
            row = _rows(engine, target)[0]
            assert (row.state, row.attempts, row.lease_owner) == ("received", 0, "w1")
            stop.set()
        return next(cycles)

    def step(doc: Document, at: datetime) -> StepResult:
        calls.append(doc.id)
        if len(calls) == 1:
            blocker.execute("BEGIN IMMEDIATE")
        return processor.process(doc, at)

    run_loop(engine, "w1", step, POLICY, 0.01, stop, clock)
    blocker.close()
    assert calls == [target, target]
    row, _, _, payables = _rows(engine, target)
    assert (row.state, payables) == ("reconciled", 1)
    events = _worker_events(caplog)
    assert [(e["event"], e.get("correlation_id")) for e in events] == [
        ("document_step_failed", target),
        ("worker_cycle_failed", None),
        ("document_step", target),
    ]
    assert events[1]["error"] == "OperationalError: database is locked"


def test_two_workers_with_the_same_nfe_the_loser_retries_and_ends_in_c03(
    processor: Processor,
) -> None:
    """The unique business key refuses the second commit; the retry sees the winner (C03)."""
    engine = processor.engine
    loser = _upload(processor, (DEMO / "nfe" / "nfe_0006.xml").read_bytes(), "n.xml")
    winner = _upload(
        processor,
        (DEMO / "danfe" / "danfe_0006.pdf").read_bytes(),
        "d.pdf",
        AT + timedelta(seconds=1),
    )

    def slow(doc: Document, at: datetime) -> StepResult:
        result = processor.process(doc, at)
        assert result.document.state is DocumentState.RECONCILED
        done = run_once(engine, "w2", processor.step(), at, POLICY)
        assert done is not None and (done.id, done.state) == (winner, DocumentState.RECONCILED)
        return result

    first = run_once(engine, "w1", slow, AT, POLICY)
    assert first is not None
    assert (first.id, first.state, first.attempts) == (loser, DocumentState.RECEIVED, 1)
    assert _rows(engine, loser)[3] == 0
    again = run_once(engine, "w1", processor.step(), AT + POLICY.delay(1), POLICY)
    assert again is not None and again.state is DocumentState.EXCEPTION
    assert [f.code for f in again.findings] == ["C03"]
    assert _rows(engine, loser)[3] == 0 < _rows(engine, winner)[3]


def test_worker_that_lost_its_lease_counts_no_attempt(
    processor: Processor, caplog: pytest.LogCaptureFixture
) -> None:
    engine = processor.engine
    target = _pending(processor, DocumentState.RECEIVED)
    caplog.set_level(logging.INFO, logger="helix.worker")

    def slow(doc: Document, at: datetime) -> StepResult:
        assert claim(engine, "w2", at + POLICY.lease, POLICY.lease) is not None
        return processor.process(doc, at)

    with pytest.raises(LeaseLostError):
        run_once(engine, "w1", slow, AT, POLICY)
    row, _, _, payables = _rows(engine, target)
    assert (row.state, row.attempts, row.lease_owner, payables) == ("received", 0, "w2", 0)
    assert _worker_events(caplog) == []


def test_failed_commit_of_a_claim_leaves_no_lease_and_no_open_transaction(
    processor: Processor,
) -> None:
    target = _pending(processor, DocumentState.RECEIVED)
    locked = OperationalError("COMMIT", {}, sqlite3.OperationalError("database is locked"))
    failing = FailingCommit(processor, target, locked, times=0)
    failing.armed = True
    with pytest.raises(OperationalError):
        claim(processor.engine, "w1", AT, POLICY.lease)
    assert _rows(processor.engine, target)[0].lease_owner is None
    doc = run_once(processor.engine, "w2", failing.step, AT, POLICY)
    assert doc is not None and doc.state is DocumentState.RECONCILED
