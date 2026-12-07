from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest

from helix.domain.document import DocumentFormat, DocumentKind
from helix.domain.errors import InvariantViolationError
from helix.domain.extraction import (
    Extraction,
    ExtractionSource,
    boleto_to_fields,
    human_extraction,
    invoice_to_fields,
    parse_boleto,
    parse_fields,
    parse_invoice,
)
from helix.domain.matching import BoletoData, BoletoFields
from helix.domain.rules.boleto import validate_boleto
from helix.domain.rules.check_digits import digitable_line_general_dv
from helix.domain.rules.nfe import InvoiceFields

from .conftest import AT, BOLETO_DATA, INSTALLMENT, SUPPLIER

INVOICE = InvoiceFields(
    issuer_cnpj=SUPPLIER,
    recipient_cnpj="99999999000191",
    number="5",
    series="1",
    access_key="3" * 44,
    issued_at=datetime.fromisoformat("2026-12-01T10:00:00+00:00"),
    total=Decimal("100.00"),
    items_total=Decimal("100.00"),
    order_reference="pedido-1",
    installments=(INSTALLMENT,),
)
BOLETO = BoletoFields("1" * 47, BOLETO_DATA, "pedido-1", "001")


def test_fields_round_trip_without_losing_decimals() -> None:
    assert parse_invoice(invoice_to_fields(INVOICE)) == INVOICE
    assert parse_boleto(boleto_to_fields(BOLETO)) == BOLETO
    assert invoice_to_fields(INVOICE)["total"] == "100.00"


def test_issue_without_time_is_stored_and_read_back_as_a_date() -> None:
    """#88: a DANFE prints no issue time, so none is stored."""
    danfe = replace(INVOICE, issued_at=date(2026, 12, 1))
    stored = invoice_to_fields(danfe)
    assert stored["issued_at"] == "2026-12-01"
    back = parse_invoice(stored).issued_at
    assert back == date(2026, 12, 1) and not isinstance(back, datetime)


def test_extraction_stored_before_the_date_only_issue_still_parses() -> None:
    stored = {**invoice_to_fields(INVOICE), "issued_at": "2018-04-20T16:27:22-03:00"}
    back = parse_invoice(stored).issued_at
    assert isinstance(back, datetime)
    assert back.isoformat() == "2018-04-20T16:27:22-03:00"


@pytest.mark.parametrize(
    ("format", "issued_at", "accepted"),
    [
        (DocumentFormat.XML, "2026-12-01T10:00:00+00:00", True),
        (DocumentFormat.XML, "2026-12-01", False),
        (DocumentFormat.PDF, "2026-12-01", True),
        (DocumentFormat.PDF, "2026-12-01T00:00:00+00:00", False),
        (DocumentFormat.IMAGE, "2026-12-01", True),
    ],
)
def test_correction_keeps_the_issue_precision_of_the_source(
    format: DocumentFormat, issued_at: str, accepted: bool
) -> None:
    fields = {**invoice_to_fields(INVOICE), "issued_at": issued_at}
    if accepted:
        e = human_extraction("d1", 2, fields, "u-a", DocumentKind.NFE, format, AT)
        assert e.fields["issued_at"] == issued_at
        return
    with pytest.raises(InvariantViolationError, match="issued_at of an NF-e"):
        human_extraction("d1", 2, fields, "u-a", DocumentKind.NFE, format, AT)


@pytest.mark.parametrize(
    "patch",
    [
        {"total": "cem"},
        {"total": 100.0},  # money never as float
        {"issued_at": "2026-12-01T10:00:00"},  # naive datetime
        {"issued_at": "20261201"},  # only YYYY-MM-DD is a date without time
        {"issued_at": "2026-02-30"},
        {"installments": "001"},
        {"installments": [{"number": "001", "due_date": "x", "amount": "1.00"}]},
        {"number": ""},
    ],
)
def test_invalid_invoice_fields_are_refused(patch: dict[str, Any]) -> None:
    with pytest.raises(InvariantViolationError, match="invalid nfe fields"):
        parse_fields(DocumentKind.NFE, {**invoice_to_fields(INVOICE), **patch})


def test_missing_boleto_field_is_refused() -> None:
    fields = boleto_to_fields(BOLETO)
    del fields["due_date"]
    with pytest.raises(InvariantViolationError):
        parse_fields(DocumentKind.BOLETO, fields)


def test_human_extraction_must_parse_and_records_author() -> None:
    pdf = DocumentFormat.PDF
    e = human_extraction("d1", 2, boleto_to_fields(BOLETO), "u-a", DocumentKind.BOLETO, pdf, AT)
    assert e.source is ExtractionSource.HUMAN and e.created_by == "u-a"
    with pytest.raises(InvariantViolationError):
        human_extraction("d1", 2, {"amount": "1.00"}, "u-a", DocumentKind.BOLETO, pdf, AT)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"version": 0},
        {"fields": {}},
        {"source": ExtractionSource.LLM},  # LLM without prompt/model version
        {"prompt_version": "p1", "model": "m1"},  # parser with LLM provenance
        {"created_by": "u-a"},  # parser with a human author
        {"source": ExtractionSource.HUMAN},  # human without author
    ],
)
def test_extraction_invariants(kwargs: dict[str, Any]) -> None:
    base: dict[str, Any] = {
        "document_id": "d1",
        "version": 1,
        "fields": {"a": "1"},
        "source": ExtractionSource.PARSER,
        "created_at": AT,
    }
    with pytest.raises(InvariantViolationError):
        Extraction(**{**base, **kwargs})


def test_extraction_fields_are_read_only() -> None:
    e = Extraction("d1", 1, {"a": "1"}, ExtractionSource.PARSER, AT)
    with pytest.raises(TypeError):
        e.fields["a"] = "2"  # type: ignore[index]  # proving immutability


def test_blank_fields_of_a_human_extraction_are_all_named() -> None:
    danfe = {**invoice_to_fields(INVOICE), "issued_at": "2026-12-01"}
    row = {**danfe["installments"][0], "due_date": " "}
    fields = {**danfe, "total": "", "order_reference": None, "installments": [row]}
    with pytest.raises(InvariantViolationError) as exc:
        human_extraction("d1", 1, fields, "u-a", DocumentKind.NFE, DocumentFormat.PDF, AT)
    assert str(exc.value) == (
        "missing required fields: total, order_reference, installment 1 due_date"
    )


def test_money_typed_with_comma_is_refused_with_the_expected_format() -> None:
    with pytest.raises(InvariantViolationError, match=r"amount '1.234,56' must be a number like"):
        parse_boleto({**boleto_to_fields(BOLETO), "amount": "1.234,56"})


def test_boleto_rules_over_typed_fields() -> None:
    """External line of the demo batch: 123.23 due 2018-06-20; factor 0000 has no due date."""
    line = "90193680847326547394983531952857875610000012323"
    data = BoletoData("46539063000111", Decimal("123.23"), date(2018, 6, 20))
    good = BoletoFields(line, data, "pedido-1", "001")
    assert validate_boleto(good) == ()
    next_day = replace(data, due_date=date(2018, 6, 21))
    assert [f.code for f in validate_boleto(replace(good, data=next_day))] == ["R05"]
    blank_due = line[:33] + "0000" + line[37:]
    blank_due = blank_due[:32] + digitable_line_general_dv(blank_due) + blank_due[33:]
    assert [f.code for f in validate_boleto(replace(good, digitable_line=blank_due))] == ["R08"]


@pytest.mark.parametrize("due", [date.max, date.min])
def test_due_date_at_the_edge_of_the_calendar_is_r05(due: date) -> None:
    line = "90193680847326547394983531952857875610000012323"
    data = BoletoData("46539063000111", Decimal("123.23"), due)
    findings = validate_boleto(BoletoFields(line, data, "pedido-1", "001"))
    assert [f.code for f in findings] == ["R05"]


@pytest.mark.parametrize("name", ["total", "items_total"])
def test_negative_invoice_money_is_refused_and_zero_is_not(name: str) -> None:
    fields = invoice_to_fields(INVOICE)
    with pytest.raises(InvariantViolationError, match=f"^{name} must be a finite, non-negative"):
        parse_invoice({**fields, name: "-0.01"})
    with pytest.raises(InvariantViolationError, match=f"^{name} must be a finite, non-negative"):
        parse_invoice({**fields, name: "NaN"})
    assert getattr(parse_invoice({**fields, name: "0.00"}), name) == 0
