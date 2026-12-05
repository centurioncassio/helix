import hashlib
import json
from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from helix.adapters.extraction.nfe_xml import Duplicata, read_nfe, to_invoice
from helix.application.reconcile_nfe import order_lookup, reconcile_nfe
from helix.domain.document import Document, DocumentFormat, DocumentKind, DocumentState
from helix.domain.errors import InvariantViolationError
from helix.domain.payable import PayableState
from helix.domain.rules.nfe import InvoiceFields, Order, check_issue_after_purchase
from helix.generator.batch import DEFAULT_SEED
from helix.generator.identity import supplier_for

DEMO = Path(__file__).resolve().parents[2] / "data" / "demo"
AT = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def _truths() -> list[dict[str, Any]]:
    return [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((DEMO / "gabarito").glob("nfe_*.json"))
    ]


def _catalog(truths: list[dict[str, Any]]) -> list[Order]:
    seen: dict[str, Order] = {}
    for t in truths:
        o = t["source_order"]
        seen[o["order_id"]] = Order(
            order_id=o["order_id"],
            supplier_cnpj=supplier_for(o["seller_id"], DEFAULT_SEED).cnpj,
            purchased_at=datetime.fromisoformat(o["purchased_at"]),
            expected_value=Decimal(o["expected_value"]),
        )
    return list(seen.values())


def _doc(data: bytes, id: str) -> Document:
    return Document(
        id=id,
        kind=DocumentKind.NFE,
        format=DocumentFormat.XML,
        content_hash=hashlib.sha256(data).hexdigest(),
        state=DocumentState.EXTRACTED,
    )


def run_batch() -> list[tuple[dict[str, Any], set[str]]]:
    """Run every demo NF-e through the use case in file order; return (truth, rule codes)."""
    truths = _truths()
    find = order_lookup(_catalog(truths))
    registered: set[str] = set()
    results = []
    order = sorted(truths, key=lambda t: t["file"].replace("_reenvio", "~"))
    for truth in order:
        data = (DEMO / truth["file"]).read_bytes()
        invoice, problems = to_invoice(read_nfe(data))
        outcome = reconcile_nfe(_doc(data, truth["file"]), invoice, problems, find, registered, AT)
        if invoice is not None and outcome.document.state is DocumentState.RECONCILED:
            registered.add(invoice.access_key)
        results.append((truth, {f.code for f in outcome.document.findings}))
    return results


def test_gabarito_recall_100_and_no_false_exception_on_clean() -> None:
    results = run_batch()
    expected: Counter[str] = Counter()
    hit: Counter[str] = Counter()
    false_on_clean = 0
    for truth, codes in results:
        rules = {e["rule"] for e in truth["injected_errors"]}
        for rule in rules:
            expected[rule] += 1
            hit[rule] += rule in codes
        if not rules and codes:
            false_on_clean += 1
    assert expected and hit == expected
    assert false_on_clean == 0


def test_clean_nfe_creates_one_payable_per_installment() -> None:
    truth = next(t for t in _truths() if not t["injected_errors"])
    data = (DEMO / truth["file"]).read_bytes()
    invoice, problems = to_invoice(read_nfe(data))
    outcome = reconcile_nfe(
        _doc(data, "n1"), invoice, problems, order_lookup(_catalog(_truths())), set(), AT
    )
    assert outcome.document.state is DocumentState.RECONCILED
    assert len(outcome.payables) == len(truth["expected_fields"]["duplicatas"])
    assert all(p.state is PayableState.AWAITING_BOLETO for p in outcome.payables)
    assert len(outcome.actions) == 2 + len(outcome.payables)


def _clean_invoice() -> tuple[InvoiceFields, Order]:
    truth = next(t for t in _truths() if not t["injected_errors"])
    invoice, _ = to_invoice(read_nfe((DEMO / truth["file"]).read_bytes()))
    assert invoice is not None
    order = next(o for o in _catalog(_truths()) if o.order_id == truth["order_reference"])
    return invoice, order


def test_installments_not_summing_to_total_block_payables_i4() -> None:
    invoice, order = _clean_invoice()
    last = invoice.installments[-1]
    cut = replace(last, amount=last.amount - Decimal("0.01"))
    broken = replace(invoice, installments=(*invoice.installments[:-1], cut))
    outcome = reconcile_nfe(_doc(b"x", "n1"), broken, (), order_lookup([order]), set(), AT)
    assert outcome.document.state is DocumentState.EXCEPTION
    assert "R06" in {f.code for f in outcome.document.findings}
    assert outcome.payables == ()


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"access_key": "1" * 44}, "R02"),
        ({"series": "2"}, "R03"),
        ({"recipient_cnpj": "11222333000180"}, "R01"),
        ({"order_reference": None}, "R08"),
    ],
)
def test_validation_rules_flag_tampered_fields(change: dict[str, Any], code: str) -> None:
    invoice, order = _clean_invoice()
    outcome = reconcile_nfe(
        _doc(b"x", "n1"), replace(invoice, **change), (), order_lookup([order]), set(), AT
    )
    assert code in {f.code for f in outcome.document.findings}
    assert outcome.payables == ()


def test_due_before_issue_is_r07() -> None:
    invoice, order = _clean_invoice()
    first = replace(invoice.installments[0], due_date=date(2000, 1, 1))
    broken = replace(invoice, installments=(first, *invoice.installments[1:]))
    outcome = reconcile_nfe(_doc(b"x", "n1"), broken, (), order_lookup([order]), set(), AT)
    assert "R07" in {f.code for f in outcome.document.findings}


def test_supplier_mismatch_is_c01_and_duplicate_key_is_c03() -> None:
    invoice, order = _clean_invoice()
    other = replace(order, supplier_cnpj="11222333000181")
    outcome = reconcile_nfe(
        _doc(b"x", "n1"), invoice, (), order_lookup([other]), {invoice.access_key}, AT
    )
    assert {f.code for f in outcome.document.findings} == {"C01", "C03"}


def test_ambiguous_order_prefix_is_not_found() -> None:
    a = Order("abc1", "11222333000181", AT, Decimal("1.00"))
    b = replace(a, order_id="abc2")
    assert order_lookup([a, b])("abc") is None
    assert order_lookup([a, b])("abc1") == a


def test_malformed_due_date_becomes_r08_at_the_boundary() -> None:
    fields = read_nfe((DEMO / "nfe" / "nfe_0004.xml").read_bytes())
    bad = replace(fields, duplicatas=(Duplicata("001", "2018-13-40", Decimal("1.00")),))
    invoice, problems = to_invoice(bad)
    assert invoice is None
    assert [p.code for p in problems] == ["R08"]
    outcome = reconcile_nfe(_doc(b"x", "n1"), None, problems, order_lookup([]), set(), AT)
    assert outcome.document.state is DocumentState.EXCEPTION


def test_rejects_non_nfe_document() -> None:
    doc = replace(_doc(b"x", "b1"), kind=DocumentKind.BOLETO)
    with pytest.raises(InvariantViolationError):
        reconcile_nfe(doc, None, (), order_lookup([]), set(), AT)


def _with_vprod(data: bytes, delta: str) -> bytes:
    """Raise the first item's vProd by `delta`, leaving vNF and the duplicatas untouched."""
    text = data.decode()
    start = text.index("<vProd>")
    end = text.index("</vProd>", start)
    value = Decimal(text[start + 7 : end]) + Decimal(delta)
    return (text[:start] + f"<vProd>{value:.2f}" + text[end:]).encode()


def test_items_not_summing_to_total_is_r06() -> None:
    truth = next(t for t in _truths() if not t["injected_errors"])
    data = _with_vprod((DEMO / truth["file"]).read_bytes(), "0.01")
    invoice, problems = to_invoice(read_nfe(data))
    outcome = reconcile_nfe(
        _doc(data, "n1"), invoice, problems, order_lookup(_catalog(_truths())), set(), AT
    )
    assert outcome.document.state is DocumentState.EXCEPTION
    assert {f.code for f in outcome.document.findings} == {"R06"}
    assert outcome.payables == ()


def test_r07_compares_real_offsets_with_sao_paulo_purchase() -> None:
    invoice, order = _clean_invoice()
    purchase = replace(order, purchased_at=datetime(2018, 4, 20, 12, 0))  # naive = SP (-03:00)
    utc_before = datetime(2018, 4, 20, 14, 30, tzinfo=UTC)  # 11:30 in SP: before purchase
    utc_after = datetime(2018, 4, 20, 15, 30, tzinfo=UTC)  # 12:30 in SP: after purchase
    early = check_issue_after_purchase(replace(invoice, issued_at=utc_before), purchase)
    late = check_issue_after_purchase(replace(invoice, issued_at=utc_after), purchase)
    assert [f.code for f in early] == ["R07"]
    assert late == ()
