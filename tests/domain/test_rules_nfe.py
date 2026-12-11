"""Exact-output tests of R01-R08, C01 and C03: code, severity and reason (#23)."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from decimal import Decimal
from typing import Self

import pytest

from helix.domain.document import Finding
from helix.domain.matching import Installment
from helix.domain.rules.nfe import (
    InvoiceFields,
    Order,
    check_access_key,
    check_cnpjs,
    check_due_dates,
    check_duplicate,
    check_installment_numbers,
    check_installments_total,
    check_issue_after_purchase,
    check_key_fields,
    check_order,
    check_required,
    reconcile_invoice,
    validate_invoice,
)

ISSUER = "11222333000181"
RECIPIENT = "11444777000161"
KEY = (
    "35261111222333000181550010000001231123456787"  # 35|2611|ISSUER|55|001|000000123|1|12345678|DV
)
ISSUED = datetime(2026, 11, 2, 10, 0)
TOTAL = Decimal("100.00")

VALID = InvoiceFields(
    issuer_cnpj=ISSUER,
    recipient_cnpj=RECIPIENT,
    number="123",
    series="1",
    access_key=KEY,
    issued_at=ISSUED,
    total=TOTAL,
    items_total=TOTAL,
    order_reference="ORD1",
    installments=(Installment("001", date(2026, 12, 2), TOTAL),),
)
ORDER = Order("ORD1", ISSUER, datetime(2026, 11, 1, 9, 0), TOTAL)


def err(code: str, reason: str) -> Finding:
    return Finding(code, "error", reason)


def test_valid_invoice_has_no_findings() -> None:
    assert validate_invoice(VALID) == ()
    assert reconcile_invoice(VALID, ORDER, set()) == ()


def test_r01_reports_each_invalid_cnpj_with_its_role() -> None:
    assert check_cnpjs(replace(VALID, issuer_cnpj="11222333000182")) == (
        err("R01", "CNPJ do emitente '11222333000182' com dígitos verificadores inválidos"),
    )
    assert check_cnpjs(replace(VALID, recipient_cnpj="11444777000162")) == (
        err("R01", "CNPJ do destinatário '11444777000162' com dígitos verificadores inválidos"),
    )


def test_r02_invalid_key() -> None:
    bad = KEY[:43] + str((int(KEY[43]) + 1) % 10)
    assert check_access_key(replace(VALID, access_key=bad)) == (
        err("R02", f"chave de acesso {bad!r} inválida"),
    )


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            {"issued_at": datetime(2026, 10, 2)},
            "data de emissão (AAMM) '2610' difere da chave de acesso, '2611'",
        ),
        (
            {"issuer_cnpj": RECIPIENT},
            f"CNPJ do emitente {RECIPIENT!r} difere da chave de acesso, {ISSUER!r}",
        ),
        ({"series": "2"}, "série '002' difere da chave de acesso, '001'"),
        ({"number": "124"}, "número '000000124' difere da chave de acesso, '000000123'"),
    ],
)
def test_r03_names_the_divergent_field(change: dict[str, object], reason: str) -> None:
    assert check_key_fields(replace(VALID, **change)) == (err("R03", reason),)  # type: ignore[arg-type]


def test_r06_items_total_and_tolerance() -> None:
    off = replace(VALID, items_total=Decimal("100.03"))
    assert check_installments_total(off) == (
        err("R06", "soma dos itens 100.03 difere do total 100.00"),
    )
    assert check_installments_total(off, Decimal("0.03")) == ()
    assert validate_invoice(off, Decimal("0.03")) == ()


def test_r06_installments_total_and_tolerance() -> None:
    off = replace(VALID, installments=(Installment("001", date(2026, 12, 2), Decimal("100.03")),))
    assert check_installments_total(off) == (
        err("R06", "soma das duplicatas difere do total da NF-e (I4)"),
    )
    assert check_installments_total(off, Decimal("0.03")) == ()
    assert validate_invoice(off, Decimal("0.03")) == ()


def test_r07_due_date_on_issue_date_passes_and_earlier_fails() -> None:
    same = replace(VALID, installments=(Installment("001", date(2026, 11, 2), TOTAL),))
    assert check_due_dates(same) == ()
    early = replace(VALID, installments=(Installment("002", date(2026, 11, 1), TOTAL),))
    assert check_due_dates(early) == (
        err("R07", "duplicata 002 vence em 2026-11-01, antes da emissão em 2026-11-02"),
    )


def test_r07_issue_before_purchase_naive_and_aware() -> None:
    purchase = datetime(2026, 11, 2, 10, 0)
    order = replace(ORDER, purchased_at=purchase)
    assert check_issue_after_purchase(VALID, order) == ()
    earlier = replace(VALID, issued_at=datetime(2026, 11, 2, 9, 59))
    assert check_issue_after_purchase(earlier, order) == (
        err("R07", "emitida em 2026-11-02, antes da compra em 2026-11-02"),
    )
    aware = replace(VALID, issued_at=datetime(2026, 11, 2, 13, 0, tzinfo=UTC))
    assert check_issue_after_purchase(aware, order) == ()
    aware_early = replace(VALID, issued_at=datetime(2026, 11, 2, 12, 59, tzinfo=UTC))
    assert len(check_issue_after_purchase(aware_early, order)) == 1


@pytest.mark.parametrize(
    ("purchased_at", "issued", "passes"),
    [
        (datetime(2026, 11, 2, 23, 59), date(2026, 11, 2), True),  # same day, any hour
        (datetime(2026, 11, 2, 0, 0), date(2026, 11, 1), False),  # the day before
        (datetime(2026, 11, 2, 23, 59), date(2026, 11, 3), True),
        # The purchase day is the one in Sao Paulo: 01:00 UTC is still the previous day there.
        (datetime(2026, 11, 3, 1, 0, tzinfo=UTC), date(2026, 11, 2), True),
        (datetime(2026, 11, 3, 3, 0, tzinfo=UTC), date(2026, 11, 2), False),
    ],
)
def test_r07_issue_without_time_is_compared_by_day(
    purchased_at: datetime, issued: date, passes: bool
) -> None:
    """#88: a DANFE prints the issue date only."""
    order = replace(ORDER, purchased_at=purchased_at)
    findings = check_issue_after_purchase(replace(VALID, issued_at=issued), order)
    if passes:
        assert findings == ()
    else:
        assert findings == (
            err("R07", f"emitida em {issued}, antes da compra em {purchased_at:%Y-%m-%d}"),
        )


class _OnTokyoMachine(datetime):
    """A datetime whose *local* zone is UTC+9, whatever the zone of the machine running the test."""

    def astimezone(self, tz: tzinfo | None = None) -> Self:
        return super().astimezone(tz or timezone(timedelta(hours=9)))


def test_r07_purchase_day_does_not_depend_on_the_machine_zone() -> None:
    order = replace(ORDER, purchased_at=_OnTokyoMachine(2026, 11, 2, 23, 59))
    assert check_issue_after_purchase(replace(VALID, issued_at=date(2026, 11, 2)), order) == ()


def test_r07_due_date_and_r03_with_an_issue_without_time() -> None:
    danfe = replace(VALID, issued_at=date(2026, 11, 2))
    assert validate_invoice(danfe) == ()
    same = replace(danfe, installments=(Installment("001", date(2026, 11, 2), TOTAL),))
    assert check_due_dates(same) == ()
    early = replace(danfe, installments=(Installment("001", date(2026, 11, 1), TOTAL),))
    assert check_due_dates(early) == (
        err("R07", "duplicata 001 vence em 2026-11-01, antes da emissão em 2026-11-02"),
    )
    assert check_key_fields(replace(danfe, issued_at=date(2026, 10, 2))) == (
        err("R03", "data de emissão (AAMM) '2610' difere da chave de acesso, '2611'"),
    )


@pytest.mark.parametrize(
    ("change", "name"),
    [
        ({"number": "12a"}, "number"),
        ({"series": ""}, "series"),
        ({"order_reference": None}, "order_reference"),
        ({"order_reference": ""}, "order_reference"),
    ],
)
def test_r08_each_missing_field(change: dict[str, object], name: str) -> None:
    assert check_required(replace(VALID, **change)) == (  # type: ignore[arg-type]
        err("R08", f"{name} ausente ou em formato inválido"),
    )


def test_r08_reports_all_missing_fields_in_order() -> None:
    bad = replace(VALID, number="x", series="y", order_reference=None)
    assert [f.reason for f in check_required(bad)] == [
        "number ausente ou em formato inválido",
        "series ausente ou em formato inválido",
        "order_reference ausente ou em formato inválido",
    ]


def test_c03_duplicate_key() -> None:
    assert check_duplicate(VALID, {KEY}) == (err("C03", f"chave de acesso {KEY} já registrada"),)
    assert check_duplicate(VALID, set()) == ()


def test_c01_order_not_found_supplier_and_total() -> None:
    assert check_order(VALID, None) == (err("C01", "pedido 'ORD1' não encontrado"),)
    assert check_order(VALID, replace(ORDER, supplier_cnpj=RECIPIENT)) == (
        err("C01", "emitente difere do fornecedor do pedido"),
    )
    assert check_order(VALID, replace(ORDER, expected_value=Decimal("100.03"))) == (
        err("C01", "total 100.00 difere do valor esperado do pedido, 100.03"),
    )


def test_c01_total_tolerance_reaches_check_order_and_reconcile_invoice() -> None:
    order = replace(ORDER, expected_value=Decimal("100.03"))
    assert check_order(VALID, order, Decimal("0.03")) == ()
    assert reconcile_invoice(VALID, order, set(), Decimal("0.03")) == ()
    assert len(reconcile_invoice(VALID, order, set())) == 1


def test_reconcile_invoice_orders_duplicate_order_then_purchase_date() -> None:
    late = replace(ORDER, purchased_at=datetime(2026, 11, 3, 9, 0))
    codes = [f.code for f in reconcile_invoice(VALID, late, {KEY})]
    assert codes == ["C03", "R07"]


def test_r08_installment_number_repeated_whatever_the_amounts() -> None:
    def rows(*numbers: str) -> InvoiceFields:
        due, part = date(2026, 12, 2), TOTAL / len(numbers)
        return replace(VALID, installments=tuple(Installment(n, due, part) for n in numbers))

    repeated = err("R08", "número de duplicata '001' repetido 2 vezes na NF-e")
    assert validate_invoice(rows("001", "001")) == (repeated,)
    assert check_installment_numbers(rows("002", "001", "002", "001", "002")) == (
        err("R08", "número de duplicata '002' repetido 3 vezes na NF-e"),
        repeated,
    )
    assert validate_invoice(rows("1", "001")) == ()  # two payables in the database as well


@pytest.mark.parametrize("blank", ["", " ", "\t\n", "\u00a0"])
def test_r08_installment_without_number_is_named_by_position_and_not_as_repeated(
    blank: str,
) -> None:
    due, part = date(2026, 12, 2), TOTAL / 4
    rows = tuple(Installment(n, due, part) for n in ("001", blank, "002", blank))
    assert validate_invoice(replace(VALID, installments=rows)) == (
        err("R08", "duplicata 2 sem número"),
        err("R08", "duplicata 4 sem número"),
    )
    assert check_installment_numbers(replace(VALID, installments=())) == ()
