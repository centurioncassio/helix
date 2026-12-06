from datetime import date
from decimal import Decimal

import pytest

from helix.domain.errors import InvariantViolationError
from helix.domain.matching import (
    BoletoData,
    Installment,
    boleto_matches_installment,
    installments_match_total,
    invoice_matches_order,
)
from helix.domain.money import within_tolerance

from .conftest import BOLETO_DATA, INSTALLMENT, SUPPLIER

D = Decimal


def test_money_must_be_decimal_not_float() -> None:
    with pytest.raises(InvariantViolationError):
        Installment("1", date(2027, 1, 1), 10.0)  # type: ignore[arg-type]  # float rejected
    with pytest.raises(InvariantViolationError):
        BoletoData(SUPPLIER, D("-1"), date(2027, 1, 1))
    with pytest.raises(InvariantViolationError):
        within_tolerance(D("1"), D("NaN"))


def test_zero_tolerance_by_default() -> None:
    assert within_tolerance(D("10.00"), D("10.00"))
    assert not within_tolerance(D("10.00"), D("10.01"))
    assert within_tolerance(D("10.00"), D("10.01"), D("0.01"))


def test_i4_installments_sum_equals_total() -> None:
    parts = [
        Installment("1", date(2027, 1, 1), D("60.00")),
        Installment("2", date(2027, 2, 1), D("40.00")),
    ]
    assert installments_match_total(parts, D("100.00"))
    assert not installments_match_total(parts, D("100.01"))


def test_i3_invoice_matches_order() -> None:
    assert invoice_matches_order(SUPPLIER, SUPPLIER, D("100"), D("100"))
    assert not invoice_matches_order(SUPPLIER, "99999999000191", D("100"), D("100"))
    assert not invoice_matches_order(SUPPLIER, SUPPLIER, D("100"), D("99.99"))


def test_i5_boleto_matches_installment() -> None:
    assert boleto_matches_installment(BOLETO_DATA, SUPPLIER, INSTALLMENT)
    assert not boleto_matches_installment(BOLETO_DATA, "99999999000191", INSTALLMENT)
    other_amount = BoletoData(SUPPLIER, D("100.01"), INSTALLMENT.due_date)
    assert not boleto_matches_installment(other_amount, SUPPLIER, INSTALLMENT)
    other_due = BoletoData(SUPPLIER, D("100.00"), date(2027, 1, 11))
    assert not boleto_matches_installment(other_due, SUPPLIER, INSTALLMENT)


def test_tolerance_is_applied_by_every_matching_predicate() -> None:
    tol = Decimal("0.03")
    installment = Installment("001", date(2027, 1, 10), Decimal("100.03"))
    assert not installments_match_total([installment], Decimal("100.00"))
    assert installments_match_total([installment], Decimal("100.00"), tol)
    assert not invoice_matches_order("a", "a", Decimal("100.00"), Decimal("100.03"))
    assert invoice_matches_order("a", "a", Decimal("100.00"), Decimal("100.03"), tol)
    boleto = BoletoData("c", Decimal("100.00"), date(2027, 1, 10))
    assert not boleto_matches_installment(boleto, "c", installment)
    assert boleto_matches_installment(boleto, "c", installment, tol)


def test_no_installments_sum_to_decimal_zero() -> None:
    assert installments_match_total([], Decimal("0.00"))


def test_amount_invariant_messages_name_the_field() -> None:
    with pytest.raises(InvariantViolationError, match="installment amount must be Decimal"):
        Installment("001", date(2027, 1, 10), 1.5)  # type: ignore[arg-type]
    with pytest.raises(InvariantViolationError, match="boleto amount must be Decimal"):
        BoletoData("c", 1.5, date(2027, 1, 10))  # type: ignore[arg-type]
