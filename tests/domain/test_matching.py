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
