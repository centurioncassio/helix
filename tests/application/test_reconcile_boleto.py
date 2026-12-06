import functools
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from helix.adapters.extraction.boleto_pdf import read_boleto
from helix.adapters.extraction.nfe_xml import read_nfe, to_invoice
from helix.application.reconcile_boleto import reconcile_boleto
from helix.application.reconcile_nfe import order_lookup, reconcile_nfe
from helix.domain.document import Document, DocumentFormat, DocumentKind, DocumentState, Finding
from helix.domain.errors import InvariantViolationError
from helix.domain.matching import BoletoFields
from helix.domain.payable import Payable, PayableState

from .test_reconcile_nfe import DEMO, _catalog, _doc, _truths

AT = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


@functools.cache
def _payables() -> tuple[Payable, ...]:
    """Payables born from the demo NF-e through the real NF-e use case."""
    truths = _truths()
    find = order_lookup(_catalog(truths))
    registered: set[str] = set()
    payables: list[Payable] = []
    for truth in sorted(truths, key=lambda t: t["file"].replace("_reenvio", "~")):
        data = (DEMO / truth["file"]).read_bytes()
        invoice, problems = to_invoice(read_nfe(data))
        outcome = reconcile_nfe(_doc(data, truth["file"]), invoice, problems, find, registered, AT)
        if invoice is not None and outcome.document.state is DocumentState.RECONCILED:
            registered.add(invoice.access_key)
        payables.extend(outcome.payables)
    return tuple(payables)


def _boleto_truths() -> list[dict[str, Any]]:
    return [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((DEMO / "gabarito").glob("boleto_*.json"))
    ]


def _boleto_doc(data: bytes, id: str) -> Document:
    return Document(
        id=id,
        kind=DocumentKind.BOLETO,
        format=DocumentFormat.PDF,
        content_hash=hashlib.sha256(data).hexdigest(),
        state=DocumentState.EXTRACTED,
    )


def _fields(truth: dict[str, Any]) -> BoletoFields:
    fields, findings = read_boleto((DEMO / truth["file"]).read_bytes())
    assert findings == ()
    assert fields is not None
    return fields


def run_boletos() -> tuple[list[tuple[dict[str, Any], Document]], dict[str, Payable]]:
    """Every demo boleto through the use case against the payables of the demo NF-e."""
    by_id = {p.id: p for p in _payables()}
    lines: set[str] = set()
    results = []
    for truth in _boleto_truths():
        data = (DEMO / truth["file"]).read_bytes()
        fields, findings = read_boleto(data)
        taken = {p.boleto_id for p in by_id.values() if p.boleto_id}
        outcome = reconcile_boleto(
            _boleto_doc(data, truth["file"]), fields, findings, by_id.values(), lines, taken, AT
        )
        if outcome.payable is not None:
            by_id[outcome.payable.id] = outcome.payable
        if fields is not None and outcome.document.state is DocumentState.RECONCILED:
            lines.add(fields.digitable_line)
        results.append((truth, outcome.document))
    return results, by_id


def test_every_boleto_matches_its_duplicata_and_every_divergence_is_an_exception() -> None:
    results, payables = run_boletos()
    expected_match = [t for t, _ in results if t["expected_outcome"] == "matched"]
    expected_exc = [t for t, _ in results if t["expected_outcome"] == "exception"]
    matched = [t for t, d in results if d.state is DocumentState.RECONCILED]
    exceptions = [t for t, d in results if "C02" in {f.code for f in d.findings}]
    assert expected_match and expected_exc
    assert [t["file"] for t in matched] == [t["file"] for t in expected_match]
    assert [t["file"] for t in exceptions] == [t["file"] for t in expected_exc]
    ready = [p for p in payables.values() if p.state is PayableState.READY]
    assert len(ready) == len(expected_match)
    assert len({p.boleto_id for p in ready}) == len(ready)  # I6: one boleto per payable


def _clean() -> tuple[dict[str, Any], Payable, BoletoFields]:
    truth = next(t for t in _boleto_truths() if t["expected_outcome"] == "matched")
    fields = _fields(truth)
    payable = next(
        p
        for p in _payables()
        if p.order_id == fields.order_id and p.installment.number == fields.installment_number
    )
    return truth, payable, fields


def _run(fields: BoletoFields, payables: list[Payable], lines: frozenset[str] = frozenset()) -> Any:
    return reconcile_boleto(_boleto_doc(b"b", "b1"), fields, (), payables, lines, set(), AT)


def test_matching_boleto_makes_the_payable_ready_i5() -> None:
    _, payable, fields = _clean()
    outcome = _run(fields, [payable])
    assert outcome.document.state is DocumentState.RECONCILED
    assert outcome.payable.state is PayableState.READY
    assert outcome.payable.boleto_id == "b1"


@pytest.mark.parametrize(
    ("amount", "days"), [(Decimal("0.01"), 0), (Decimal(0), 1), (Decimal("-0.01"), -1)]
)
def test_divergent_boleto_goes_to_exception_i5(amount: Decimal, days: int) -> None:
    _, payable, fields = _clean()
    data = replace(
        fields.data,
        amount=fields.data.amount + amount,
        due_date=fields.data.due_date + timedelta(days=days),
    )
    outcome = _run(replace(fields, data=data), [payable])
    assert outcome.document.state is DocumentState.EXCEPTION
    assert [f.code for f in outcome.document.findings] == ["C02"]
    assert outcome.payable is None


def test_boleto_of_another_beneficiary_never_matches() -> None:
    _, payable, fields = _clean()
    other = replace(fields, data=replace(fields.data, beneficiary_cnpj="11222333000181"))
    outcome = _run(other, [payable])
    assert outcome.document.state is DocumentState.EXCEPTION
    assert outcome.payable is None


def test_payable_already_with_a_boleto_rejects_a_second_one_i6() -> None:
    _, payable, fields = _clean()
    first = _run(fields, [payable]).payable
    outcome = reconcile_boleto(
        _boleto_doc(b"c", "b2"), fields, (), [first], frozenset(), {"b1"}, AT
    )
    assert outcome.document.state is DocumentState.EXCEPTION
    assert "I6" in outcome.document.findings[0].reason


def test_boleto_already_taken_cannot_match_another_payable_i6() -> None:
    _, payable, fields = _clean()
    validated = _boleto_doc(b"b", "b1").validation_passed(AT).entity
    with pytest.raises(InvariantViolationError, match="I6"):
        payable.match_boleto(validated, fields.data, {"b1"}, AT)


def test_same_digitable_line_twice_is_a_duplicate_c03() -> None:
    _, payable, fields = _clean()
    outcome = _run(fields, [payable], frozenset({fields.digitable_line}))
    assert [f.code for f in outcome.document.findings] == ["C03"]


def test_boleto_without_payable_goes_to_exception_with_c02() -> None:
    _, _, fields = _clean()
    outcome = _run(fields, [])
    assert outcome.document.state is DocumentState.EXCEPTION
    assert [f.code for f in outcome.document.findings] == ["C02"]
    assert outcome.payable is None


def test_extraction_findings_send_the_boleto_to_exception() -> None:
    finding = Finding("R04", "error", "digitable line has invalid check digits")
    outcome = reconcile_boleto(
        _boleto_doc(b"x", "b1"), None, (finding,), [], frozenset(), set(), AT
    )
    assert outcome.document.state is DocumentState.EXCEPTION
