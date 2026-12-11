"""Exact outcomes of the reconciliation use cases: findings, actions, time, tolerance (#23)."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from helix.application.reconcile_boleto import match_validated_boleto, reconcile_boleto
from helix.application.reconcile_nfe import order_lookup, reconcile_nfe
from helix.domain.document import Document, DocumentFormat, DocumentKind, DocumentState, Finding
from helix.domain.errors import InvariantViolationError
from helix.domain.payable import PayableState

from .test_reconcile_boleto import AT, _boleto_doc, _clean
from .test_reconcile_nfe import _clean_invoice, _doc

TOL = Decimal("0.03")


def _states(actions: tuple[object, ...]) -> list[str]:
    return [a.to_state for a in actions]  # type: ignore[attr-defined]


def test_reconcile_nfe_rejects_a_non_nfe_document() -> None:
    invoice, order = _clean_invoice()
    with pytest.raises(InvariantViolationError, match=r"^reconcile_nfe requires an NF-e document$"):
        reconcile_nfe(_boleto_doc(b"b", "b1"), invoice, (), order_lookup([order]), set(), AT)


def test_nfe_validation_failure_records_one_action_at_the_given_time() -> None:
    invoice, order = _clean_invoice()
    outcome = reconcile_nfe(
        _doc(b"x", "n1"), replace(invoice, series="2"), (), order_lookup([order]), set(), AT
    )
    assert _states(outcome.actions) == ["exception"]
    assert outcome.actions[0].at == AT


def test_nfe_without_invoice_goes_to_exception_with_extraction_findings() -> None:
    finding = Finding("R08", "error", "número ausente ou em formato inválido")
    outcome = reconcile_nfe(_doc(b"x", "n1"), None, (finding,), order_lookup([]), set(), AT)
    assert outcome.document.findings == (finding,)
    assert _states(outcome.actions) == ["exception"]


def test_nfe_reconciliation_failure_records_validated_then_exception() -> None:
    invoice, _ = _clean_invoice()
    outcome = reconcile_nfe(_doc(b"x", "n1"), invoice, (), order_lookup([]), set(), AT)
    assert outcome.document.state is DocumentState.EXCEPTION
    assert [f.code for f in outcome.document.findings] == ["C01"]
    assert _states(outcome.actions) == ["validated", "exception"]
    assert {a.at for a in outcome.actions} == {AT}


def test_nfe_success_stamps_every_action_with_the_given_time() -> None:
    invoice, order = _clean_invoice()
    outcome = reconcile_nfe(_doc(b"x", "n1"), invoice, (), order_lookup([order]), set(), AT)
    assert outcome.document.state is DocumentState.RECONCILED
    assert {a.at for a in outcome.actions} == {AT}
    assert len(outcome.payables) == len(invoice.installments)


def test_nfe_tolerance_reaches_validation_and_reconciliation() -> None:
    invoice, order = _clean_invoice()
    lookup = order_lookup([order])
    off_items = replace(invoice, items_total=invoice.total + TOL)
    assert reconcile_nfe(_doc(b"x", "n1"), off_items, (), lookup, set(), AT).payables == ()
    ok = reconcile_nfe(_doc(b"x", "n1"), off_items, (), lookup, set(), AT, TOL)
    assert ok.document.state is DocumentState.RECONCILED
    off_order = replace(order, expected_value=order.expected_value + TOL)
    lookup2 = order_lookup([off_order])
    assert reconcile_nfe(_doc(b"x", "n1"), invoice, (), lookup2, set(), AT).payables == ()
    ok2 = reconcile_nfe(_doc(b"x", "n1"), invoice, (), lookup2, set(), AT, TOL)
    assert ok2.document.state is DocumentState.RECONCILED


def test_reconcile_boleto_rejects_a_non_boleto_document() -> None:
    _, payable, fields = _clean()
    nfe = _doc(b"x", "n1")
    with pytest.raises(
        InvariantViolationError, match=r"^reconcile_boleto requires a boleto document$"
    ):
        reconcile_boleto(nfe, fields, (), [payable], frozenset(), set(), AT)


def test_extraction_findings_fail_the_boleto_even_when_fields_were_read() -> None:
    _, payable, fields = _clean()
    finding = Finding("R04", "error", "x")
    outcome = reconcile_boleto(
        _boleto_doc(b"b", "b1"), fields, (finding,), [payable], frozenset(), set(), AT
    )
    assert outcome.document.state is DocumentState.EXCEPTION
    assert outcome.document.findings == (finding,)
    assert outcome.payable is None
    assert _states(outcome.actions) == ["exception"]
    assert outcome.actions[0].at == AT


def test_boleto_without_fields_and_without_findings_is_an_invariant_violation() -> None:
    with pytest.raises(InvariantViolationError, match="an exception needs at least one finding"):
        reconcile_boleto(_boleto_doc(b"b", "b1"), None, (), [], frozenset(), set(), AT)


def test_boleto_match_records_validated_reconciled_and_payable_actions_at_the_given_time() -> None:
    _, payable, fields = _clean()
    outcome = reconcile_boleto(
        _boleto_doc(b"b", "b1"), fields, (), [payable], frozenset(), set(), AT
    )
    assert _states(outcome.actions) == ["validated", "reconciled", "ready"]
    assert {a.at for a in outcome.actions} == {AT}


def test_boleto_without_payable_records_validated_then_exception_actions() -> None:
    _, _, fields = _clean()
    outcome = reconcile_boleto(_boleto_doc(b"b", "b1"), fields, (), [], frozenset(), set(), AT)
    assert _states(outcome.actions) == ["validated", "exception"]


def test_boleto_tolerance_reaches_the_match_and_the_payable() -> None:
    _, payable, fields = _clean()
    data = replace(fields.data, amount=fields.data.amount + TOL)
    off = replace(fields, data=data)
    strict = reconcile_boleto(_boleto_doc(b"b", "b1"), off, (), [payable], frozenset(), set(), AT)
    assert strict.document.state is DocumentState.EXCEPTION
    loose = reconcile_boleto(
        _boleto_doc(b"b", "b1"), off, (), [payable], frozenset(), set(), AT, TOL
    )
    assert loose.document.state is DocumentState.RECONCILED
    assert loose.payable is not None
    assert loose.payable.state is PayableState.READY


def test_boleto_c03_duplicate_line_reason_and_action_time() -> None:
    _, payable, fields = _clean()
    outcome = reconcile_boleto(
        _boleto_doc(b"b", "b1"),
        fields,
        (),
        [payable],
        frozenset({fields.digitable_line}),
        set(),
        AT,
    )
    assert outcome.document.findings == (Finding("C03", "error", "linha digitável já registrada"),)
    assert _states(outcome.actions) == ["validated", "exception"]
    assert {a.at for a in outcome.actions} == {AT}


def test_boleto_two_candidate_payables_is_c02_i6() -> None:
    _, payable, fields = _clean()
    twin = replace(payable, id=payable.id + "-twin")
    outcome = reconcile_boleto(
        _boleto_doc(b"b", "b1"), fields, (), [payable, twin], frozenset(), set(), AT
    )
    assert outcome.document.findings == (
        Finding("C02", "error", "mais de um título para este boleto (I6)"),
    )


def test_boleto_payable_that_already_has_a_boleto_is_c02_i6() -> None:
    _, payable, fields = _clean()
    busy = replace(payable, state=PayableState.READY)
    outcome = reconcile_boleto(_boleto_doc(b"b", "b1"), fields, (), [busy], frozenset(), set(), AT)
    assert outcome.document.findings == (
        Finding("C02", "error", f"o título {busy.id} já tem boleto (I6)"),
    )


def test_boleto_divergence_reason_names_both_sides_c02_i5() -> None:
    _, payable, fields = _clean()
    data = replace(
        fields.data,
        amount=fields.data.amount + Decimal("1.00"),
        due_date=fields.data.due_date + timedelta(days=1),
    )
    outcome = reconcile_boleto(
        _boleto_doc(b"b", "b1"), replace(fields, data=data), (), [payable], frozenset(), set(), AT
    )
    inst = payable.installment
    assert outcome.document.findings == (
        Finding(
            "C02",
            "error",
            f"boleto de {data.amount} com vencimento em {data.due_date} "
            f"difere da duplicata de {inst.amount} com vencimento em {inst.due_date} (I5)",
        ),
    )
    assert _states(outcome.actions) == ["validated", "exception"]


@pytest.mark.parametrize(
    "document",
    [
        Document("n1", DocumentKind.NFE, DocumentFormat.XML, "a" * 64, DocumentState.VALIDATED),
        Document("b1", DocumentKind.BOLETO, DocumentFormat.PDF, "a" * 64, DocumentState.EXTRACTED),
    ],
)
def test_match_validated_boleto_requires_a_validated_boleto(document: Document) -> None:
    _, payable, fields = _clean()
    with pytest.raises(
        InvariantViolationError, match=r"^match_validated_boleto requires a validated boleto$"
    ):
        match_validated_boleto(document, fields, [payable], frozenset(), set(), AT)
