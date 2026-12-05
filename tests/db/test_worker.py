import hashlib
import threading
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import ActionRow, DocumentRow
from helix.adapters.db.queue import LeaseLostError, StepResult, claim, commit_transition
from helix.application.worker import RetryPolicy, StepFailedError, run_once
from helix.domain.document import Document, DocumentState

_ROOT = Path(__file__).resolve().parents[2]
T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
POLICY = RetryPolicy(max_attempts=3, base_delay=timedelta(seconds=2), lease=timedelta(minutes=1))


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


def _seed(engine: Engine, n: int) -> None:
    with Session(engine) as s:
        for i in range(n):
            s.add(
                DocumentRow(
                    id=f"doc-{i:04d}",
                    kind="nfe",
                    format="xml",
                    content_hash=hashlib.sha256(str(i).encode()).hexdigest(),
                    original_name=f"{i}.xml",
                    size_bytes=1,
                    state="received",
                    attempts=0,
                    received_at=T0,
                )
            )
        s.commit()


def _row(engine: Engine, doc_id: str) -> DocumentRow:
    with Session(engine) as s:
        return s.execute(select(DocumentRow).where(DocumentRow.id == doc_id)).scalar_one()


def test_concurrent_workers_never_claim_the_same_document(engine: Engine) -> None:
    docs, workers = 300, 8
    _seed(engine, docs)
    claimed: list[str] = []
    lock = threading.Lock()
    start = threading.Barrier(workers)

    def work(worker_id: str) -> None:
        start.wait()
        while (doc := claim(engine, worker_id, T0, timedelta(hours=1))) is not None:
            with lock:
                claimed.append(doc.id)

    threads = [threading.Thread(target=work, args=(f"w{i}",)) for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    duplicates = [d for d, c in Counter(claimed).items() if c > 1]
    assert duplicates == []
    assert len(claimed) == docs


def test_expired_lease_is_reclaimable_and_active_lease_is_not(engine: Engine) -> None:
    _seed(engine, 1)
    assert claim(engine, "w1", T0, timedelta(minutes=1)) is not None
    assert claim(engine, "w2", T0 + timedelta(seconds=30), timedelta(minutes=1)) is None
    again = claim(engine, "w2", T0 + timedelta(minutes=1), timedelta(minutes=1))
    assert again is not None and again.id == "doc-0000"


def _always_fails(doc: Document, at: datetime) -> StepResult:
    raise StepFailedError("parser crashed")


def test_permanent_failure_ends_in_exception_with_backoff(engine: Engine) -> None:
    _seed(engine, 1)
    now = T0
    seen: list[tuple[str, int]] = []
    for expected_delay in (2, 4):
        doc = run_once(engine, "w1", _always_fails, now, POLICY)
        assert doc is not None
        seen.append((doc.state.value, doc.attempts))
        retry_at = _row(engine, "doc-0000").next_attempt_at
        assert retry_at == (now + timedelta(seconds=expected_delay)).replace(tzinfo=None)
        assert run_once(engine, "w1", _always_fails, now, POLICY) is None  # not due yet
        now += timedelta(seconds=expected_delay)
    doc = run_once(engine, "w1", _always_fails, now, POLICY)
    assert doc is not None
    seen.append((doc.state.value, doc.attempts))

    assert seen == [("received", 1), ("received", 2), ("exception", 3)]
    row = _row(engine, "doc-0000")
    assert row.state == DocumentState.EXCEPTION
    assert row.findings[0]["code"] == "EXTRACTION_FAILED"
    assert row.lease_owner is None
    assert run_once(engine, "w1", _always_fails, now + timedelta(days=1), POLICY) is None
    with Session(engine) as s:
        trail = s.scalars(select(ActionRow.to_state).order_by(ActionRow.id)).all()
    assert trail == ["received", "received", "exception"]


def test_backoff_is_exponential_and_capped() -> None:
    policy = RetryPolicy(base_delay=timedelta(seconds=2), max_delay=timedelta(seconds=10))
    assert [policy.delay(n).total_seconds() for n in (1, 2, 3, 4, 5)] == [2, 4, 8, 10, 10]


def test_success_moves_state_and_replay_is_rejected(engine: Engine) -> None:
    _seed(engine, 1)
    doc = claim(engine, "w1", T0, POLICY.lease)
    assert doc is not None
    transition = doc.extraction_succeeded(T0)
    commit_transition(engine, "w1", doc, transition, None)
    with pytest.raises(LeaseLostError):
        commit_transition(engine, "w1", doc, transition, None)
    assert _row(engine, "doc-0000").state == "extracted"
    with Session(engine) as s:
        assert len(s.scalars(select(ActionRow)).all()) == 1


def test_worker_that_lost_its_lease_cannot_write(engine: Engine) -> None:
    _seed(engine, 1)
    stale = claim(engine, "w1", T0, timedelta(minutes=1))
    assert stale is not None
    assert claim(engine, "w2", T0 + timedelta(minutes=2), timedelta(minutes=1)) is not None
    with pytest.raises(LeaseLostError):
        commit_transition(engine, "w1", stale, stale.extraction_succeeded(T0), None)
    assert _row(engine, "doc-0000").lease_owner == "w2"


def _crashes(doc: Document, at: datetime) -> StepResult:
    raise RuntimeError("unexpected bug")


def test_unexpected_exception_counts_attempts_and_ends_in_exception(engine: Engine) -> None:
    _seed(engine, 1)
    now = T0
    states = []
    for _ in range(3):
        doc = run_once(engine, "w1", _crashes, now, POLICY)
        assert doc is not None
        states.append((doc.state.value, doc.attempts))
        now += timedelta(minutes=10)
    assert states == [("received", 1), ("received", 2), ("exception", 3)]
    assert _row(engine, "doc-0000").findings[0]["reason"] == "RuntimeError: unexpected bug"
    assert run_once(engine, "w1", _crashes, now, POLICY) is None


@pytest.mark.parametrize("state", ["validated", "exception", "reconciled", "rejected"])
def test_only_pending_documents_are_claimed(engine: Engine, state: str) -> None:
    _seed(engine, 1)
    with Session(engine) as s:
        s.execute(update(DocumentRow).values(state=state))
        s.commit()
    assert claim(engine, "w1", T0, POLICY.lease) is None


def test_corrected_document_is_claimed_and_its_crash_retries_then_exception_i12(
    engine: Engine,
) -> None:
    """EXTRACTED (after a correction, ADR-0015) is pending; a failing step follows I12."""
    _seed(engine, 1)
    with Session(engine) as s:
        s.execute(update(DocumentRow).values(state="extracted"))
        s.commit()
    now = T0
    states = []
    for _ in range(3):
        doc = run_once(engine, "w1", _crashes, now, POLICY)
        assert doc is not None
        states.append((doc.state.value, doc.attempts))
        now += timedelta(minutes=10)
    assert states == [("extracted", 1), ("extracted", 2), ("exception", 3)]
    assert _row(engine, "doc-0000").findings[0]["code"] == "PROCESSING_FAILED"
