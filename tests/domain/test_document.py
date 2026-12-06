import itertools
from collections.abc import Callable

import pytest

from helix.domain.audit import ActionKind, AuditTrail, EntityKind
from helix.domain.document import (
    DOCUMENT_TRANSITIONS,
    EXTRACTION_FAILED,
    UNMATCHED_BOLETO_REASON,
    Document,
    DocumentFormat,
    DocumentKind,
    DocumentState,
    Finding,
    ensure_document_transition,
    is_resend,
)
from helix.domain.errors import IllegalTransitionError, InvariantViolationError
from helix.domain.transition import Transition

from .conftest import ANALYST, AT, HASH_A, HASH_B, doc

S = DocumentState
F = (Finding("R01", "error", "CNPJ invalido"),)

PAIRS = list(itertools.product(S, S))
LEGAL = [p for p in PAIRS if p in DOCUMENT_TRANSITIONS]
ILLEGAL = [p for p in PAIRS if p not in DOCUMENT_TRANSITIONS]


def test_table_matches_domain_md() -> None:
    assert len(LEGAL) == 10
    assert len(ILLEGAL) == 36 - 10


@pytest.mark.parametrize(("src", "dst"), LEGAL)
def test_legal_pair_allowed(src: DocumentState, dst: DocumentState) -> None:
    ensure_document_transition(src, dst)


@pytest.mark.parametrize(("src", "dst"), ILLEGAL)
def test_illegal_pair_rejected(src: DocumentState, dst: DocumentState) -> None:
    with pytest.raises(IllegalTransitionError):
        ensure_document_transition(src, dst)


Op = Callable[[Document], Transition[Document]]
OPS: dict[str, tuple[Op, DocumentState, DocumentState]] = {
    "extraction_succeeded": (lambda d: d.extraction_succeeded(AT), S.RECEIVED, S.EXTRACTED),
    "extraction_retry": (lambda d: d.extraction_failed(3, "timeout", AT), S.RECEIVED, S.RECEIVED),
    "processing_retry": (
        lambda d: d.processing_failed(3, "db busy", AT),
        S.EXTRACTED,
        S.EXTRACTED,
    ),
    "validation_passed": (lambda d: d.validation_passed(AT), S.EXTRACTED, S.VALIDATED),
    "validation_failed": (lambda d: d.validation_failed(F, AT), S.EXTRACTED, S.EXCEPTION),
    "reconciled": (lambda d: d.reconciled(AT), S.VALIDATED, S.RECONCILED),
    "reconciliation_failed": (lambda d: d.reconciliation_failed(F, AT), S.VALIDATED, S.EXCEPTION),
    "correct": (
        lambda d: d.correct(ANALYST, {"total": "1"}, {"total": "2"}, AT),
        S.EXCEPTION,
        S.EXTRACTED,
    ),
    "reject": (lambda d: d.reject(ANALYST, "nota falsa", AT), S.EXCEPTION, S.REJECTED),
}


@pytest.mark.parametrize("name", OPS)
def test_operation_from_its_source_state(name: str) -> None:
    op, src, dst = OPS[name]
    t = op(doc(src))
    assert t.entity.state is dst
    assert t.action.from_state == src
    assert t.action.to_state == dst
    assert t.action.entity is EntityKind.DOCUMENT


@pytest.mark.parametrize(
    ("name", "state"), [(n, s) for n, (_, src, _) in OPS.items() for s in S if s is not src]
)
def test_operation_from_any_other_state_rejected(name: str, state: DocumentState) -> None:
    op = OPS[name][0]
    with pytest.raises(IllegalTransitionError):
        op(doc(state))


def test_retry_then_exception_when_attempts_exhausted() -> None:
    d = doc()
    d = d.extraction_failed(2, "timeout", AT).entity
    assert (d.state, d.attempts) == (S.RECEIVED, 1)
    t = d.extraction_failed(2, "timeout", AT)
    assert (t.entity.state, t.entity.attempts) == (S.EXCEPTION, 2)
    assert t.entity.findings[0].code == EXTRACTION_FAILED


def test_max_attempts_must_be_positive() -> None:
    with pytest.raises(InvariantViolationError):
        doc().extraction_failed(0, "x", AT)


@pytest.mark.parametrize("state", [S.EXTRACTED, S.VALIDATED])
def test_exception_requires_finding(state: DocumentState) -> None:
    d = doc(state)
    with pytest.raises(InvariantViolationError):
        if state is S.EXTRACTED:
            d.validation_failed((), AT)
        else:
            d.reconciliation_failed((), AT)


@pytest.mark.parametrize("reason", ["", "   "])
def test_reject_requires_reason(reason: str) -> None:
    with pytest.raises(InvariantViolationError):
        doc(S.EXCEPTION).reject(ANALYST, reason, AT)


def test_correct_records_user_before_after_and_clears_findings() -> None:
    d = doc(S.EXTRACTED).validation_failed(F, AT).entity
    t = d.correct(ANALYST, {"total": "1"}, {"total": "2"}, AT)
    assert t.entity.findings == ()
    assert t.entity.corrected_by == {ANALYST.id}
    assert t.action.kind is ActionKind.CORRECT
    assert t.action.before == {"total": "1"}
    assert t.action.after == {"total": "2"}


def test_correct_resets_attempts_and_processing_failure_exhausts_to_exception_i12() -> None:
    d = doc(S.EXTRACTED).processing_failed(1, "boom", AT).entity
    assert d.state is S.EXCEPTION and d.attempts == 1
    assert d.findings[0].code == "PROCESSING_FAILED"
    fixed = d.correct(ANALYST, {}, {"total": "2"}, AT).entity
    assert fixed.state is S.EXTRACTED and fixed.attempts == 0


def test_receive_creates_document_and_action() -> None:
    t = Document.receive("d1", DocumentKind.NFE, DocumentFormat.XML, HASH_A, {HASH_B}, AT)
    assert t.entity.state is S.RECEIVED
    assert t.action.from_state is None


def test_receive_duplicate_hash_rejected_i1() -> None:
    assert is_resend(HASH_A, {HASH_A})
    with pytest.raises(InvariantViolationError):
        Document.receive("d2", DocumentKind.NFE, DocumentFormat.PDF, HASH_A, {HASH_A}, AT)


def test_invalid_hash_rejected() -> None:
    with pytest.raises(InvariantViolationError):
        Document("d1", DocumentKind.NFE, DocumentFormat.XML, "not-a-hash")


def test_full_happy_path_records_every_transition_i11() -> None:
    trail = AuditTrail()
    t = Document.receive("d1", DocumentKind.NFE, DocumentFormat.XML, HASH_A, set(), AT)
    trail.record(t.action)
    steps: tuple[Op, ...] = (
        lambda d: d.extraction_succeeded(AT),
        lambda d: d.validation_passed(AT),
        lambda d: d.reconciled(AT),
    )
    for step in steps:
        t = step(t.entity)
        trail.record(t.action)
    assert [a.to_state for a in trail.for_entity(EntityKind.DOCUMENT, "d1")] == [
        S.RECEIVED,
        S.EXTRACTED,
        S.VALIDATED,
        S.RECONCILED,
    ]


def _boleto_in_exception(findings: tuple[Finding, ...]) -> Document:
    boleto = Document(
        id="b1",
        kind=DocumentKind.BOLETO,
        format=DocumentFormat.PDF,
        content_hash=HASH_A,
        state=S.EXTRACTED,
    )
    return boleto.validation_failed(findings, AT).entity


def test_system_reopens_a_boleto_whose_only_exception_is_c02_without_payable() -> None:
    d = _boleto_in_exception((Finding("C02", "error", UNMATCHED_BOLETO_REASON),))
    t = d.reopen_unmatched(AT)
    assert t.entity.state is S.EXTRACTED and t.entity.findings == ()
    assert t.action.kind is ActionKind.SYSTEM


@pytest.mark.parametrize(
    "findings",
    [
        (Finding("C02", "error", "boleto differs from installment (I5)"),),
        (Finding("C03", "error", UNMATCHED_BOLETO_REASON),),
        (
            Finding("C02", "error", UNMATCHED_BOLETO_REASON),
            Finding("R04", "error", "bad check digits"),
        ),
    ],
)
def test_reopen_unmatched_is_rejected_for_other_exceptions(findings: tuple[Finding, ...]) -> None:
    with pytest.raises(IllegalTransitionError):
        _boleto_in_exception(findings).reopen_unmatched(AT)


def test_reopen_unmatched_is_rejected_for_an_nfe_and_outside_exception() -> None:
    nfe = (
        doc(S.EXTRACTED)
        .validation_failed((Finding("C02", "error", UNMATCHED_BOLETO_REASON),), AT)
        .entity
    )
    with pytest.raises(IllegalTransitionError):
        nfe.reopen_unmatched(AT)
    with pytest.raises(IllegalTransitionError):
        doc(S.VALIDATED).reopen_unmatched(AT)
