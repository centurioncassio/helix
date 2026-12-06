import itertools
from collections.abc import Callable
from decimal import Decimal

import pytest

from helix.domain.audit import ActionKind, EntityKind
from helix.domain.document import DocumentKind, DocumentState
from helix.domain.errors import IllegalTransitionError, InvariantViolationError
from helix.domain.payable import (
    PAYABLE_TRANSITIONS,
    Payable,
    PayableState,
    ensure_payable_transition,
)
from helix.domain.transition import Transition

from .conftest import ANALYST, AT, BOLETO_DATA, INSTALLMENT, MANAGER, SUPPLIER, doc

P = PayableState
DS = DocumentState
LIMIT = Decimal("1000.00")
LOW = Decimal("50.00")

PAIRS = list(itertools.product(P, P))
LEGAL = [p for p in PAIRS if p in PAYABLE_TRANSITIONS]
ILLEGAL = [p for p in PAIRS if p not in PAYABLE_TRANSITIONS]


def payable(
    state: PayableState = P.AWAITING_BOLETO, corrected_by: frozenset[str] = frozenset()
) -> Payable:
    return Payable("p1", SUPPLIER, "o1", "d1", INSTALLMENT, state=state, corrected_by=corrected_by)


def test_table_matches_domain_md() -> None:
    assert len(LEGAL) == 6


@pytest.mark.parametrize(("src", "dst"), LEGAL)
def test_legal_pair_allowed(src: PayableState, dst: PayableState) -> None:
    ensure_payable_transition(src, dst)


@pytest.mark.parametrize(("src", "dst"), ILLEGAL)
def test_illegal_pair_rejected(src: PayableState, dst: PayableState) -> None:
    with pytest.raises(IllegalTransitionError):
        ensure_payable_transition(src, dst)


Op = Callable[[Payable], Transition[Payable]]
B = doc(DS.VALIDATED, DocumentKind.BOLETO, id="b1")
OPS: dict[str, tuple[Op, PayableState, PayableState]] = {
    "match_boleto": (
        lambda p: p.match_boleto(B, BOLETO_DATA, set(), AT),
        P.AWAITING_BOLETO,
        P.READY,
    ),
    "auto_approve": (lambda p: p.auto_decide(LIMIT, AT), P.READY, P.APPROVED),
    "auto_escalate": (lambda p: p.auto_decide(LOW, AT), P.READY, P.AWAITING_APPROVAL),
    "approve": (lambda p: p.approve(MANAGER, LIMIT, AT), P.AWAITING_APPROVAL, P.APPROVED),
    "refuse": (lambda p: p.refuse(MANAGER, "sem lastro", AT), P.AWAITING_APPROVAL, P.REFUSED),
    "export": (lambda p: p.export(AT), P.APPROVED, P.EXPORTED),
}


@pytest.mark.parametrize("name", OPS)
def test_operation_from_its_source_state(name: str) -> None:
    op, src, dst = OPS[name]
    t = op(payable(src))
    assert t.entity.state is dst
    assert (t.action.from_state, t.action.to_state) == (src, dst)
    assert t.action.entity is EntityKind.PAYABLE


@pytest.mark.parametrize(
    ("name", "state"), [(n, s) for n, (_, src, _) in OPS.items() for s in P if s is not src]
)
def test_operation_from_any_other_state_rejected(name: str, state: PayableState) -> None:
    op = OPS[name][0]
    with pytest.raises(IllegalTransitionError):
        op(payable(state))


def test_i3_born_only_from_reconciled_nfe() -> None:
    t = Payable.from_installment("p1", doc(DS.RECONCILED), SUPPLIER, "o1", INSTALLMENT, AT)
    assert t.entity.state is P.AWAITING_BOLETO
    assert t.action.from_state is None
    with pytest.raises(InvariantViolationError):
        Payable.from_installment("p1", doc(DS.VALIDATED), SUPPLIER, "o1", INSTALLMENT, AT)
    boleto_doc = doc(DS.RECONCILED, DocumentKind.BOLETO)
    with pytest.raises(InvariantViolationError):
        Payable.from_installment("p1", boleto_doc, SUPPLIER, "o1", INSTALLMENT, AT)


def test_i5_boleto_must_be_validated_boleto_and_match() -> None:
    p = payable()
    with pytest.raises(InvariantViolationError):
        p.match_boleto(doc(DS.EXTRACTED, DocumentKind.BOLETO, id="b1"), BOLETO_DATA, set(), AT)
    with pytest.raises(InvariantViolationError):
        p.match_boleto(doc(DS.VALIDATED, DocumentKind.NFE, id="b1"), BOLETO_DATA, set(), AT)
    wrong = type(BOLETO_DATA)("99999999000191", BOLETO_DATA.amount, BOLETO_DATA.due_date)
    with pytest.raises(InvariantViolationError):
        p.match_boleto(B, wrong, set(), AT)


def test_i6_boleto_matches_at_most_one_payable() -> None:
    with pytest.raises(InvariantViolationError):
        payable().match_boleto(B, BOLETO_DATA, {"b1"}, AT)
    t = payable().match_boleto(B, BOLETO_DATA, set(), AT)
    assert t.entity.boleto_id == "b1"


def test_i7_correction_forces_human_approval() -> None:
    p = payable(P.READY, corrected_by=frozenset({ANALYST.id}))
    assert p.auto_decide(LIMIT, AT).entity.state is P.AWAITING_APPROVAL


def test_correction_on_boleto_propagates_to_payable() -> None:
    b = doc(DS.VALIDATED, DocumentKind.BOLETO, id="b1", corrected_by=frozenset({"u-x"}))
    assert payable().match_boleto(b, BOLETO_DATA, set(), AT).entity.corrected_by == {"u-x"}


def test_i8_analyst_only_up_to_limit() -> None:
    p = payable(P.AWAITING_APPROVAL)
    assert p.approve(ANALYST, LIMIT, AT).action.kind is ActionKind.APPROVE
    with pytest.raises(InvariantViolationError):
        p.approve(ANALYST, LOW, AT)
    assert p.approve(MANAGER, LOW, AT).entity.state is P.APPROVED


def test_i8_analyst_boundary_is_exact() -> None:
    p = payable(P.AWAITING_APPROVAL)
    cent = Decimal("0.01")
    assert p.approve(ANALYST, p.amount, AT).entity.state is P.APPROVED
    with pytest.raises(InvariantViolationError):
        p.approve(ANALYST, p.amount - cent, AT)
    assert p.approve(MANAGER, p.amount - cent, AT).entity.state is P.APPROVED


def test_i9_corrector_cannot_approve() -> None:
    p = payable(P.AWAITING_APPROVAL, corrected_by=frozenset({MANAGER.id}))
    with pytest.raises(InvariantViolationError):
        p.approve(MANAGER, LIMIT, AT)
    assert p.approve(ANALYST, LIMIT, AT).entity.state is P.APPROVED


def test_i10_refuse_requires_reason() -> None:
    with pytest.raises(InvariantViolationError):
        payable(P.AWAITING_APPROVAL).refuse(MANAGER, "", AT)


def test_awaiting_boleto_only_goes_to_ready() -> None:
    targets = {dst for src, dst in PAYABLE_TRANSITIONS if src is P.AWAITING_BOLETO}
    assert targets == {P.READY}
    for dst in P:
        if dst is not P.READY:
            with pytest.raises(IllegalTransitionError):
                ensure_payable_transition(P.AWAITING_BOLETO, dst)


def test_limit_must_be_decimal() -> None:
    with pytest.raises(InvariantViolationError):
        payable(P.READY).auto_decide(1000.0, AT)  # type: ignore[arg-type]  # float rejected
