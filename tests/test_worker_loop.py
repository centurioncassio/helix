import threading
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import DocumentRow
from helix.adapters.db.queue import StepResult, claim
from helix.adapters.extraction.readers import default_readers
from helix.adapters.ingestion.upload import ingest_upload
from helix.application.process_document import Processor
from helix.application.worker import RetryPolicy, run_once
from helix.domain.document import Document, DocumentKind, DocumentState
from helix.worker import run_loop

_ROOT = Path(__file__).resolve().parents[1]
AT = datetime(2026, 1, 1, tzinfo=UTC)
NFE = (_ROOT / "data/demo/nfe/nfe_0001.xml").read_bytes()


def _engine(tmp_path: Path) -> Engine:
    url = f"sqlite:///{tmp_path / 'helix.db'}"
    config = Config(_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(_ROOT / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "head")
    return make_engine(url)


def _upload(engine: Engine, tmp_path: Path) -> None:
    with Session(engine) as s, s.begin():
        ingest_upload(s, tmp_path / "storage", NFE, "a.xml", DocumentKind.NFE, AT)


def _row(engine: Engine) -> DocumentRow:
    with Session(engine) as s:
        return s.scalars(select(DocumentRow)).one()


def test_stop_during_a_cycle_commits_the_step_and_releases_the_lease(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    _upload(engine, tmp_path)
    processor = Processor(engine, tmp_path / "storage", default_readers(), Decimal("1000"))
    stop = threading.Event()

    def step(doc: Document, at: datetime) -> StepResult:
        stop.set()  # SIGTERM arrives mid-cycle
        return processor.process(doc, at)

    run_loop(engine, "w1", step, RetryPolicy(), 0.01, stop, clock=lambda: AT)
    row = _row(engine)
    assert row.state != DocumentState.RECEIVED.value
    assert row.lease_owner is None
    assert row.lease_until is None


def test_idle_loop_exits_promptly_when_stopped(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    stop = threading.Event()
    threading.Timer(0.1, stop.set).start()
    run_loop(engine, "w1", lambda d, a: StepResult(d, ()), RetryPolicy(), 30, stop)
    assert stop.is_set()


def test_killed_worker_lease_expires_and_next_worker_resumes(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    _upload(engine, tmp_path)
    policy = RetryPolicy()
    assert claim(engine, "dead", AT, policy.lease) is not None
    seen: list[str] = []

    def step(doc: Document, at: datetime) -> StepResult:
        seen.append(doc.id)
        return StepResult(doc, ())

    assert run_once(engine, "w2", step, AT, policy) is None
    assert seen == []
    assert run_once(engine, "w2", step, AT + policy.lease, policy) is not None
    assert len(seen) == 1
