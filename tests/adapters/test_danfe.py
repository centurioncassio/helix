"""#88: DANFE read by code (native PDF) and by AI (scan), both without inventing a field."""

import json
import re
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from helix.adapters.extraction import danfe_pdf
from helix.adapters.extraction.boleto_pdf import UnreadablePdfError, pdf_text
from helix.adapters.extraction.danfe_pdf import read_danfe
from helix.adapters.extraction.llm.extractor import read_scanned_danfe
from helix.adapters.extraction.llm.provider import LLMRequest, LLMResponse, RecordedProvider
from helix.adapters.extraction.nfe_xml import read_nfe, to_invoice
from helix.generator.danfe import render_danfe

DEMO = Path("data/demo")
NATIVE = DEMO / "danfe" / "danfe_0004.pdf"
GOOD: dict[str, Any] = {
    "access_key": "3518 0426 6794 0600 0136 5500 1000 0000 0119 3320 9641",
    "issuer_cnpj": "26.679.406/0001-36",
    "recipient_cnpj": "99.999.999/0001-91",
    "number": "000000001",
    "series": "1",
    "issue_date": "2018-04-20",
    "total": "262.11",
    "freight": "47.11",
    "insurance": "2.00",
    "discount": "5.00",
    "other_expenses": "1.00",
    "ipi": "1.50",
    "icms_st": "0.50",
    "order_reference": "6f2c54b3b1fcaef37893185bd79b7b61",
    "item_totals": ["200.00", "15.00"],
    "installments": [{"number": "001", "due_date": "2018-05-20", "amount": "262.11"}],
}


class FakeProvider:
    model = "fake"

    def __init__(self, **changes: object) -> None:
        self.text = json.dumps({**GOOD, **changes})

    def generate(self, request: LLMRequest, correlation_id: str | None) -> LLMResponse:
        assert request.prompt_version == "danfe_v2"
        return LLMResponse(self.text, self.model, 1, 1)


def test_native_danfe_equals_its_xml_except_for_what_it_does_not_print() -> None:
    files = sorted((DEMO / "danfe").glob("*.pdf"))
    assert len(files) == 100
    for path in files:
        danfe, problems = read_danfe(path.read_bytes())
        xml, _ = to_invoice(
            read_nfe(
                (DEMO / "nfe" / path.name.replace("danfe", "nfe")).with_suffix(".xml").read_bytes()
            )
        )
        assert problems == () and danfe is not None and xml is not None
        assert isinstance(xml.issued_at, datetime) and not isinstance(danfe.issued_at, datetime)
        assert xml.order_reference and danfe.order_reference
        assert danfe.order_reference.startswith(xml.order_reference)
        printed = replace(
            xml, issued_at=xml.issued_at.date(), order_reference=danfe.order_reference
        )
        assert danfe == printed, path.name


@pytest.mark.parametrize(
    ("printed", "replacement", "reason"),
    [
        ("CHAVE DE ACESSO", "X", "access_key"),
        ("DATA DA EMISSÃO\n", "DATA DA EMISSÃO\nX ", "issue_date"),
        ("VALOR TOTAL DA NOTA", "X", "total"),
        ("VALOR DO FRETE", "X", "items_total"),
        ("Pedido ", "X", "order_reference"),
        ("FATURA / DUPLICATAS", "X", "installments"),
        ("RESERVADO AO FISCO", "Pedido " + "0" * 32, "order_reference"),  # two different orders
    ],
)
def test_native_field_missing_or_ambiguous_is_r08(
    monkeypatch: pytest.MonkeyPatch, printed: str, replacement: str, reason: str
) -> None:
    text = pdf_text(NATIVE.read_bytes())
    assert printed in text
    monkeypatch.setattr(danfe_pdf, "pdf_text", lambda _: text.replace(printed, replacement))
    fields, findings = read_danfe(b"")
    assert fields is None
    expected = (
        "duplicatas ausentes na DANFE" if reason == "installments" else f"{reason} ausente na DANFE"
    )
    assert [(f.code, f.reason) for f in findings] == [("R08", expected)]


def test_native_money_with_thousands_and_header_charges(monkeypatch: pytest.MonkeyPatch) -> None:
    text = pdf_text((DEMO / "danfe" / "danfe_0000.pdf").read_bytes())
    for old, new in (
        ("VALOR TOTAL DA NOTA\n262,11", "VALOR TOTAL DA NOTA\n1.262,11"),
        ("VALOR DO SEGURO\n0,00", "VALOR DO SEGURO\n1.001,00"),
        ("DESCONTO\n0,00\nOUTRAS", "DESCONTO\n1,00\nOUTRAS"),
    ):
        assert old in text
        text = text.replace(old, new)
    monkeypatch.setattr(danfe_pdf, "pdf_text", lambda _: text)
    fields, _ = read_danfe(b"")
    assert fields is not None
    assert (fields.total, fields.items_total) == (Decimal("1262.11"), Decimal("1262.11"))


def test_unreadable_pdf_is_refused() -> None:
    with pytest.raises(UnreadablePdfError):
        read_danfe(b"not a pdf")


def test_scanned_answer_becomes_fields_and_the_code_does_the_sum() -> None:
    fields, findings = read_scanned_danfe(b"x", FakeProvider())
    assert findings == () and fields is not None
    assert fields.number == "1"
    assert fields.access_key == "35180426679406000136550010000000011933209641"
    assert (fields.issuer_cnpj, fields.recipient_cnpj) == ("26679406000136", "99999999000191")
    assert fields.issued_at == date(2018, 4, 20) and not isinstance(fields.issued_at, datetime)
    assert fields.items_total == Decimal("262.11")


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"access_key": "123"}, "resposta da IA fora do formato esperado"),
        ({"approved": True}, "resposta da IA fora do formato esperado"),
        ({"total": 262.11}, "resposta da IA fora do formato esperado"),
        ({"issue_date": "2018-02-30"}, "resposta da IA fora do formato esperado"),
        ({"issue_date": "2018-04-20T00:00:00"}, "resposta da IA fora do formato esperado"),
        ({"issue_date": None}, "issue_date ausente na DANFE"),
        ({"item_totals": []}, "items_total ausente na DANFE"),
        ({"item_totals": ["215.00", None]}, "items_total ausente na DANFE"),
        ({"freight": None}, "items_total ausente na DANFE"),
        ({"installments": []}, "duplicatas ausentes na DANFE"),
        (
            {
                "installments": [
                    *GOOD["installments"],
                    {"number": "002", "due_date": None, "amount": "1.00"},
                ]
            },
            "duplicatas ausentes na DANFE",
        ),
    ],
)
def test_scanned_answer_refused_is_r08(changes: dict[str, Any], reason: str) -> None:
    fields, findings = read_scanned_danfe(b"x", FakeProvider(**changes))
    assert fields is None
    assert [(f.code, f.reason) for f in findings] == [("R08", reason)]


def test_scanned_without_recording_is_an_exception(tmp_path: Path) -> None:
    fields, findings = read_scanned_danfe(b"x", RecordedProvider(tmp_path))
    assert fields is None
    assert [f.code for f in findings] == ["R08"]


def test_native_danfe_of_many_pages_is_read_whole() -> None:
    xml = (DEMO / "nfe" / "nfe_0004.xml").read_text("utf-8")
    item = re.search(r"    <det nItem=\"1\">.*?</det>\n", xml, re.DOTALL)
    assert item
    items = "".join(item.group(0).replace('nItem="1"', f'nItem="{n}"') for n in range(1, 41))
    xml = xml.replace(item.group(0), items)
    xml = xml.replace(
        "<vProd>99.95</vProd>\n        <vFrete>23.28",
        "<vProd>3998.00</vProd>\n        <vFrete>931.20",
    )
    xml = xml.replace("123.23", "4929.20")
    dup = re.search(r"      <dup>.*?</dup>\n", xml, re.DOTALL)
    assert dup
    second = dup.group(0).replace("<nDup>001", "<nDup>002")
    halves = dup.group(0).replace("4929.20", "2464.60") + second.replace("4929.20", "2464.60")
    xml = xml.replace(dup.group(0), halves)
    expected, _ = to_invoice(read_nfe(xml.encode()))
    pdf = render_danfe(xml)
    assert len(re.findall(rb"/Type\s*/Page\b", pdf)) > 1
    danfe, problems = read_danfe(pdf)
    assert problems == () and danfe is not None and expected is not None
    assert (danfe.items_total, len(danfe.installments)) == (expected.items_total, 2)
    assert danfe.installments == expected.installments
    assert danfe.total == expected.total == Decimal("4929.20")
