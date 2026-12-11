"""Document reads and state-guarded human transitions (no worker lease involved)."""

from dataclasses import dataclass

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from helix.adapters.db.audit import record_action
from helix.adapters.db.extractions import insert_extraction
from helix.adapters.db.models import DocumentRow
from helix.domain.document import Document, DocumentFormat, DocumentKind, DocumentState, Finding
from helix.domain.extraction import Extraction
from helix.domain.transition import Transition


class StaleDocumentError(Exception):
    """The document is no longer in the state the transition started from."""


def _to_domain(r: DocumentRow) -> Document:
    return Document(
        id=r.id,
        kind=DocumentKind(r.kind),
        format=DocumentFormat(r.format),
        content_hash=r.content_hash,
        state=DocumentState(r.state),
        attempts=r.attempts,
        findings=tuple(Finding(**f) for f in r.findings),
        corrected_by=frozenset(r.corrected_by),
    )


def load_document_row(engine: Engine, document_id: str) -> DocumentRow | None:
    with Session(engine, expire_on_commit=False) as session:
        return session.get(DocumentRow, document_id)


def load_document(engine: Engine, document_id: str) -> Document | None:
    row = load_document_row(engine, document_id)
    return None if row is None else _to_domain(row)


def list_document_rows(engine: Engine, state: DocumentState) -> list[DocumentRow]:
    with Session(engine, expire_on_commit=False) as session:
        stmt = (
            select(DocumentRow)
            .where(DocumentRow.state == state.value)
            .order_by(DocumentRow.received_at, DocumentRow.id)
        )
        return list(session.scalars(stmt))


@dataclass(frozen=True, slots=True)
class DocumentCounts:
    total: int
    by_state: dict[str, int]
    corrected: int
    reconciled_direct: int


def count_documents(engine: Engine) -> DocumentCounts:
    """Counts by state, and by whether a human ever corrected the document."""
    with Session(engine) as session:
        rows = session.execute(select(DocumentRow.state, DocumentRow.corrected_by)).all()
    by_state: dict[str, int] = {}
    for state, _ in rows:
        by_state[state] = by_state.get(state, 0) + 1
    return DocumentCounts(
        total=len(rows),
        by_state=by_state,
        corrected=sum(1 for _, corrected_by in rows if corrected_by),
        reconciled_direct=sum(
            1 for state, corrected_by in rows if state == "reconciled" and not corrected_by
        ),
    )


def commit_document_transition(
    engine: Engine, source: Document, transition: Transition[Document]
) -> None:
    """Write the new state and its action atomically, only if the state is still `source`'s."""
    with Session(engine) as session, session.begin():
        apply_document_transition(session, source, transition, transition.entity.id)


def commit_correction(
    engine: Engine, source: Document, transition: Transition[Document], extraction: Extraction
) -> None:
    """The corrected state, its action and the human extraction version, atomically (ADR-0015)."""
    with Session(engine) as session, session.begin():
        apply_document_transition(session, source, transition, transition.entity.id)
        insert_extraction(session, extraction)


def apply_document_transition(
    session: Session,
    source: Document,
    transition: Transition[Document],
    correlation_id: str,
    business_key: str | None = None,
) -> None:
    """State-guarded write of a document not held by a worker lease, inside the caller's tx."""
    doc = transition.entity
    values: dict[str, object] = {
        "state": doc.state.value,
        "attempts": doc.attempts,
        "findings": [
            {"code": f.code, "severity": f.severity, "reason": f.reason} for f in doc.findings
        ],
        "corrected_by": sorted(doc.corrected_by),
    }
    if business_key is not None:
        values["business_key"] = business_key
    stmt = (
        update(DocumentRow)
        .where(DocumentRow.id == doc.id, DocumentRow.state == source.state.value)
        .values(**values)
    )
    if session.execute(stmt).rowcount != 1:  # type: ignore[attr-defined]  # CursorResult
        raise StaleDocumentError(f"document {doc.id}: not in state {source.state}")
    record_action(session, transition.action, correlation_id=correlation_id)


def documents_in(engine: Engine, kind: DocumentKind, state: DocumentState) -> list[Document]:
    with Session(engine) as session:
        stmt = (
            select(DocumentRow)
            .where(DocumentRow.kind == kind.value, DocumentRow.state == state.value)
            .order_by(DocumentRow.received_at, DocumentRow.id)
        )
        return [_to_domain(r) for r in session.scalars(stmt)]


def registered_business_keys(engine: Engine) -> set[str]:
    """Access keys and digitable lines of reconciled documents (C03)."""
    with Session(engine) as session:
        stmt = select(DocumentRow.business_key).where(DocumentRow.business_key.is_not(None))
        return {k for k in session.scalars(stmt) if k is not None}
