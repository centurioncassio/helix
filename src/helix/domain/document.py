"""Document aggregate and its state machine (docs/domain.md)."""

import re
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from helix.domain.audit import Action, ActionKind, EntityKind, User
from helix.domain.errors import IllegalTransitionError, InvariantViolationError
from helix.domain.transition import Transition


class DocumentKind(StrEnum):
    NFE = "nfe"
    BOLETO = "boleto"


class DocumentFormat(StrEnum):
    XML = "xml"
    PDF = "pdf"
    IMAGE = "image"


class DocumentState(StrEnum):
    RECEIVED = "received"
    EXTRACTED = "extracted"
    VALIDATED = "validated"
    RECONCILED = "reconciled"
    EXCEPTION = "exception"
    REJECTED = "rejected"


S = DocumentState
DOCUMENT_TRANSITIONS: frozenset[tuple[DocumentState, DocumentState]] = frozenset(
    {
        (S.RECEIVED, S.EXTRACTED),
        (S.RECEIVED, S.RECEIVED),
        (S.RECEIVED, S.EXCEPTION),
        (S.EXTRACTED, S.EXTRACTED),
        (S.EXTRACTED, S.VALIDATED),
        (S.EXTRACTED, S.EXCEPTION),
        (S.VALIDATED, S.RECONCILED),
        (S.VALIDATED, S.EXCEPTION),
        (S.EXCEPTION, S.EXTRACTED),
        (S.EXCEPTION, S.REJECTED),
    }
)

# A boleto never exists as XML (ADR-0008); an NF-e comes as XML or as a DANFE (PDF/image).
ACCEPTED_FORMATS: dict[DocumentKind, frozenset[DocumentFormat]] = {
    DocumentKind.NFE: frozenset(DocumentFormat),
    DocumentKind.BOLETO: frozenset({DocumentFormat.PDF, DocumentFormat.IMAGE}),
}

UNMATCHED_BOLETO_REASON = "nenhum título corresponde a este boleto"
EXTRACTION_FAILED = "EXTRACTION_FAILED"
PROCESSING_FAILED = "PROCESSING_FAILED"
CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
_SHA256 = re.compile(r"[0-9a-f]{64}")


def ensure_document_transition(source: DocumentState, target: DocumentState) -> None:
    if (source, target) not in DOCUMENT_TRANSITIONS:
        raise IllegalTransitionError(f"document: {source} -> {target}")


def kind_accepts_format(kind: DocumentKind, format: DocumentFormat) -> bool:
    """The declared kind must be consistent with the format detected from the content."""
    return format in ACCEPTED_FORMATS[kind]


def is_resend(content_hash: str, known_hashes: AbstractSet[str]) -> bool:
    """I1: a file whose hash is already known is a resend, never a new document."""
    return content_hash in known_hashes


@dataclass(frozen=True, slots=True)
class Finding:
    code: str
    severity: str
    reason: str


@dataclass(frozen=True, slots=True)
class Document:
    id: str
    kind: DocumentKind
    format: DocumentFormat
    content_hash: str
    state: DocumentState = DocumentState.RECEIVED
    attempts: int = 0
    findings: tuple[Finding, ...] = ()
    corrected_by: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not _SHA256.fullmatch(self.content_hash):
            raise InvariantViolationError("content_hash must be a lowercase SHA-256 hex digest")

    @staticmethod
    def receive(
        id: str,
        kind: DocumentKind,
        format: DocumentFormat,
        content_hash: str,
        known_hashes: AbstractSet[str],
        at: datetime,
    ) -> Transition[Document]:
        if is_resend(content_hash, known_hashes):
            raise InvariantViolationError("duplicate content hash: resend of the original (I1)")
        doc = Document(id=id, kind=kind, format=format, content_hash=content_hash)
        return Transition(doc, _action(doc, None, ActionKind.SYSTEM, at))

    def extraction_succeeded(self, at: datetime) -> Transition[Document]:
        self._require(S.RECEIVED)
        return self._move(S.EXTRACTED, at)

    def extraction_failed(
        self, max_attempts: int, reason: str, at: datetime
    ) -> Transition[Document]:
        """Transient failure retries; exhausted attempts become an exception (I12)."""
        if max_attempts < 1:
            raise InvariantViolationError("max_attempts must be >= 1")
        self._require(S.RECEIVED)
        return self._retry_or_exception(EXTRACTION_FAILED, max_attempts, reason, at)

    def processing_failed(
        self, max_attempts: int, reason: str, at: datetime
    ) -> Transition[Document]:
        """A failed rules step on an extracted document retries, then becomes an exception (I12)."""
        if max_attempts < 1:
            raise InvariantViolationError("max_attempts must be >= 1")
        self._require(S.EXTRACTED)
        return self._retry_or_exception(PROCESSING_FAILED, max_attempts, reason, at)

    def _retry_or_exception(
        self, code: str, max_attempts: int, reason: str, at: datetime
    ) -> Transition[Document]:
        attempts = self.attempts + 1
        if attempts < max_attempts:
            return self._move(self.state, at, attempts=attempts)
        finding = Finding(code, "error", reason)
        return self._move(S.EXCEPTION, at, attempts=attempts, findings=(finding,))

    def validation_passed(self, at: datetime) -> Transition[Document]:
        self._require(S.EXTRACTED)
        return self._move(S.VALIDATED, at)

    def validation_failed(
        self, findings: tuple[Finding, ...], at: datetime
    ) -> Transition[Document]:
        self._require(S.EXTRACTED)
        return self._to_exception(findings, at)

    def reconciled(self, at: datetime) -> Transition[Document]:
        self._require(S.VALIDATED)
        return self._move(S.RECONCILED, at)

    def reconciliation_failed(
        self, findings: tuple[Finding, ...], at: datetime
    ) -> Transition[Document]:
        self._require(S.VALIDATED)
        return self._to_exception(findings, at)

    def correct(
        self,
        user: User,
        before: Mapping[str, object],
        after: Mapping[str, object],
        at: datetime,
    ) -> Transition[Document]:
        self._require(S.EXCEPTION)
        doc = replace(
            self,
            state=S.EXTRACTED,
            attempts=0,
            findings=(),
            corrected_by=self.corrected_by | {user.id},
        )
        return Transition(
            doc,
            _action(doc, self.state, ActionKind.CORRECT, at, user=user, before=before, after=after),
        )

    def reopen_unmatched(self, at: datetime) -> Transition[Document]:
        """System: a boleto whose sole exception is C02 without payable is re-read on arrival."""
        self._require(S.EXCEPTION)
        if self.kind is not DocumentKind.BOLETO or [(f.code, f.reason) for f in self.findings] != [
            ("C02", UNMATCHED_BOLETO_REASON)
        ]:
            raise IllegalTransitionError(
                "document: only a boleto whose sole exception is C02 without payable can reopen"
            )
        return self._move(S.EXTRACTED, at, attempts=0, findings=())

    def reject(self, user: User, reason: str, at: datetime) -> Transition[Document]:
        self._require(S.EXCEPTION)
        doc = replace(self, state=S.REJECTED)
        return Transition(
            doc, _action(doc, self.state, ActionKind.REJECT, at, user=user, reason=reason)
        )

    def _require(self, source: DocumentState) -> None:
        if self.state is not source:
            raise IllegalTransitionError(f"document: operation not allowed from {self.state}")

    def _to_exception(self, findings: tuple[Finding, ...], at: datetime) -> Transition[Document]:
        if not findings:
            raise InvariantViolationError("an exception needs at least one finding")
        return self._move(S.EXCEPTION, at, findings=findings)

    def _move(
        self,
        target: DocumentState,
        at: datetime,
        *,
        attempts: int | None = None,
        findings: tuple[Finding, ...] | None = None,
    ) -> Transition[Document]:
        ensure_document_transition(self.state, target)
        doc = replace(
            self,
            state=target,
            attempts=self.attempts if attempts is None else attempts,
            findings=self.findings if findings is None else findings,
        )
        return Transition(doc, _action(doc, self.state, ActionKind.SYSTEM, at))


def _action(
    doc: Document,
    source: DocumentState | None,
    kind: ActionKind,
    at: datetime,
    *,
    user: User | None = None,
    reason: str | None = None,
    before: Mapping[str, object] | None = None,
    after: Mapping[str, object] | None = None,
) -> Action:
    return Action(
        entity=EntityKind.DOCUMENT,
        entity_id=doc.id,
        kind=kind,
        from_state=source,
        to_state=doc.state,
        at=at,
        user=user,
        reason=reason,
        before=before or {},
        after=after or {},
    )
