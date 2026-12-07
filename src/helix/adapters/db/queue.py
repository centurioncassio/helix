"""Document queue on SQLite: atomic lease claim and lease-fenced state writes (ADR-0004/0006)."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Connection, Engine, or_, select, update
from sqlalchemy.orm import Session

from helix.adapters.db.audit import record_action
from helix.adapters.db.documents import apply_document_transition
from helix.adapters.db.extractions import insert_extraction
from helix.adapters.db.models import DocumentRow
from helix.adapters.db.payables import apply_payable_transition, insert_payable
from helix.domain.audit import Action
from helix.domain.document import (
    Document,
    DocumentFormat,
    DocumentKind,
    DocumentState,
    Finding,
)
from helix.domain.extraction import Extraction
from helix.domain.payable import Payable
from helix.domain.transition import Transition

# States the worker advances, each with a retry/exhaustion path in the domain (I12):
# RECEIVED (extraction_failed) and EXTRACTED after a correction (processing_failed, ADR-0015).
PENDING_STATES = (DocumentState.RECEIVED, DocumentState.EXTRACTED)


class LeaseLostError(Exception):
    """The worker no longer holds the lease: another worker may own the document now."""


@dataclass(frozen=True, slots=True)
class DocumentMove:
    """A transition of a document other than the claimed one (e.g. a waiting boleto)."""

    source: Document
    transition: Transition[Document]
    business_key: str | None = None


@dataclass(frozen=True, slots=True)
class StepResult:
    """Everything one worker step writes, committed in one lease-fenced transaction (I11).

    `actions` are the claimed document's transitions in order, ending in `document`.
    `payable_moves` hold (source, transition) pairs applied in order after the births.
    `extraction` is the new extraction version of the claimed document, if this step read one.
    """

    document: Document
    actions: tuple[Action, ...]
    business_key: str | None = None
    births: tuple[Transition[Payable], ...] = ()
    payable_moves: tuple[tuple[Payable, Transition[Payable]], ...] = ()
    document_moves: tuple[DocumentMove, ...] = ()
    extraction: Extraction | None = None


def _utc(at: datetime) -> datetime:
    if at.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return at.astimezone(UTC).replace(tzinfo=None)


def _begin_immediate(conn: Connection) -> None:
    # Take the write lock up front so concurrent claims serialize instead of racing on a snapshot.
    conn.exec_driver_sql("BEGIN IMMEDIATE")


def _commit(conn: Connection) -> None:
    """COMMIT; if it fails, drop the connection so that SQLite rolls the transaction back.

    After a failed COMMIT, SQLAlchemy returns the connection to the pool without a rollback: the
    write would stay open, holding the lock, and could be committed by the next user of it.
    """
    try:
        conn.commit()
    except Exception:
        conn.invalidate()
        raise


def claim(engine: Engine, worker_id: str, now: datetime, lease: timedelta) -> Document | None:
    """Lease the next due document to `worker_id` in one UPDATE … RETURNING, or return None."""
    t = DocumentRow
    due = (
        select(t.id)
        .where(
            t.state.in_([s.value for s in PENDING_STATES]),
            or_(t.lease_until.is_(None), t.lease_until <= _utc(now)),
            or_(t.next_attempt_at.is_(None), t.next_attempt_at <= _utc(now)),
        )
        .order_by(t.received_at, t.id)
        .limit(1)
        .scalar_subquery()
    )
    stmt = (
        update(DocumentRow)
        .where(t.id == due)
        .values(lease_owner=worker_id, lease_until=_utc(now + lease))
        .returning(*DocumentRow.__table__.c)
    )
    with engine.connect() as conn:
        _begin_immediate(conn)
        row = conn.execute(stmt).mappings().first()
        _commit(conn)
    if row is None:
        return None
    return Document(
        id=row["id"],
        kind=DocumentKind(row["kind"]),
        format=DocumentFormat(row["format"]),
        content_hash=row["content_hash"],
        state=DocumentState(row["state"]),
        attempts=row["attempts"],
        findings=tuple(Finding(**f) for f in row["findings"]),
        corrected_by=frozenset(row["corrected_by"]),
    )


def commit_transition(
    engine: Engine,
    worker_id: str,
    source: Document,
    transition: Transition[Document],
    next_attempt_at: datetime | None,
) -> None:
    """Write the new state and its action in one transaction, only while holding the lease."""
    commit_step(
        engine,
        worker_id,
        source,
        StepResult(transition.entity, (transition.action,)),
        next_attempt_at,
    )


def commit_step(
    engine: Engine,
    worker_id: str,
    source: Document,
    result: StepResult,
    next_attempt_at: datetime | None,
) -> None:
    """Write the step's document state, payables and actions atomically, only with the lease.

    The lease and state guard make the write idempotent: replaying it changes nothing.
    """
    doc = result.document
    t = DocumentRow
    extra = {} if result.business_key is None else {"business_key": result.business_key}
    stmt = (
        update(DocumentRow)
        .where(t.id == doc.id, t.lease_owner == worker_id, t.state == source.state.value)
        .values(
            **extra,
            state=doc.state.value,
            attempts=doc.attempts,
            findings=[
                {"code": f.code, "severity": f.severity, "reason": f.reason} for f in doc.findings
            ],
            corrected_by=sorted(doc.corrected_by),
            lease_owner=None,
            lease_until=None,
            next_attempt_at=None if next_attempt_at is None else _utc(next_attempt_at),
        )
    )
    with engine.connect() as conn:
        _begin_immediate(conn)
        if conn.execute(stmt).rowcount != 1:
            conn.rollback()
            raise LeaseLostError(f"document {doc.id}: lease lost by {worker_id}")
        with Session(bind=conn) as session:
            if result.extraction is not None:
                insert_extraction(session, result.extraction)
            for action in result.actions:
                record_action(session, action, correlation_id=doc.id)
            for birth in result.births:
                insert_payable(session, birth.entity, birth.action, doc.id)
            for payable, move in result.payable_moves:
                apply_payable_transition(session, payable, move, doc.id)
            for m in result.document_moves:
                apply_document_transition(session, m.source, m.transition, doc.id, m.business_key)
            session.flush()
        _commit(conn)
