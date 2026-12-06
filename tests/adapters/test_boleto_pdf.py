import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from helix.adapters.extraction.boleto_pdf import UnreadablePdfError, read_boleto
from helix.domain.rules.check_digits import is_valid_digitable_line
from helix.generator.boleto import BoletoSpec, render_boleto
from helix.generator.identity import supplier_for

DEMO = Path(__file__).resolve().parents[2] / "data" / "demo"


def _spec(**changes: object) -> BoletoSpec:
    base = {
        "supplier": supplier_for("ab" * 16, 7),
        "amount": Decimal("1234.56"),
        "due_date": date(2018, 3, 4),
        "document_date": date(2018, 2, 2),
        "document_number": "6/001",
        "order_id": "cd" * 16,
        "free_field": "1234567890123456789012345",
    }
    return BoletoSpec(**{**base, **changes})  # type: ignore[arg-type]  # test builder


def test_every_demo_boleto_validates_and_reads_equal_to_the_gabarito() -> None:
    truths = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((DEMO / "gabarito").glob("boleto_*.json"))
    ]
    read_equal = 0
    for truth in truths:
        expected = truth["expected_fields"]
        fields, findings = read_boleto((DEMO / truth["file"]).read_bytes())
        assert findings == (), truth["file"]
        assert fields is not None
        assert is_valid_digitable_line(expected["digitable_line"])
        got = {
            "digitable_line": fields.digitable_line,
            "beneficiary_cnpj": fields.data.beneficiary_cnpj,
            "amount": f"{fields.data.amount:.2f}",
            "due_date": fields.data.due_date.isoformat(),
            "document_number": f"{expected['document_number'].split('/')[0]}/"
            f"{fields.installment_number}",
            "order_id": fields.order_id,
        }
        read_equal += got == expected
    assert truths and read_equal == len(truths)


def test_due_date_after_the_2025_factor_restart_round_trips() -> None:
    spec = _spec(due_date=date(2026, 1, 15), document_date=date(2026, 1, 2))
    fields, findings = read_boleto(render_boleto(spec).pdf)
    assert findings == ()
    assert fields is not None
    assert fields.data.due_date == date(2026, 1, 15)
    assert fields.data.amount == Decimal("1234.56")


def test_tampered_digitable_line_is_refused_r04() -> None:
    result = render_boleto(_spec())
    line = result.digitable_line
    wrong = line[:40] + str((int(line[40]) + 1) % 10) + line[41:]
    from helix.generator.boleto import format_line

    pdf = result.pdf.replace(format_line(line).encode(), format_line(wrong).encode())
    fields, findings = read_boleto(pdf)
    assert fields is None
    assert "R04" in {f.code for f in findings}


def test_printed_amount_different_from_the_line_is_refused_r05() -> None:
    pdf = render_boleto(_spec()).pdf.replace(b"R$ 1234.56", b"R$ 1234.57")
    fields, findings = read_boleto(pdf)
    assert fields is None
    assert [f.code for f in findings] == ["R05"]


def test_invalid_beneficiary_cnpj_is_refused_r01() -> None:
    spec = _spec()
    cnpj = spec.supplier.cnpj
    pdf = render_boleto(spec).pdf
    broken = (
        f"{cnpj[0:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12]}{(int(cnpj[13]) + 1) % 10}"
    )
    good = f"{cnpj[0:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:14]}"
    fields, findings = read_boleto(pdf.replace(good.encode(), broken.encode()))
    assert fields is None
    assert "R01" in {f.code for f in findings}


def test_not_a_pdf_is_unreadable() -> None:
    with pytest.raises(UnreadablePdfError):
        read_boleto(b"%PDF-1.4 garbage")


def _bomb_pdf(size: int, in_form: bool = False) -> bytes:
    import zlib

    stream = zlib.compress(b"BT /F1 12 Tf (x) Tj ET " + b" " * size)
    page_extra = b" /Resources << /XObject << /X1 5 0 R >> >>" if in_form else b""
    flate = b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream
    flate += b"\nendstream"
    form = (
        b"<< /Type /XObject /Subtype /Form /BBox [0 0 100 100] /Length %d /Filter /FlateDecode >>"
        b"\nstream\n" % len(stream) + stream + b"\nendstream"
    )
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents 4 0 R"
        + page_extra
        + b" >>",
        b"<< /Length 8 >>\nstream\n/X1 Do  \nendstream" if in_form else flate,
    ]
    if in_form:
        objs.append(form)
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    trailer = b"trailer\n<< /Root 1 0 R /Size %d >>\nstartxref\n%d\n%%%%EOF"
    return out + trailer % (len(objs) + 1, xref)


def test_flate_bomb_is_refused_as_unreadable() -> None:
    bomb = _bomb_pdf(20_000_000)
    assert len(bomb) < 100_000
    with pytest.raises(UnreadablePdfError):
        read_boleto(bomb)


def test_unexpected_parser_exception_is_refused_as_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*_: object, **__: object) -> None:
        raise TypeError("parser bug")

    monkeypatch.setattr("helix.adapters.extraction.boleto_pdf.PdfReader", boom)
    with pytest.raises(UnreadablePdfError):
        read_boleto(b"%PDF-1.4")


def test_flate_bomb_inside_form_xobject_is_refused_as_unreadable() -> None:
    bomb = _bomb_pdf(20_000_000, in_form=True)
    assert len(bomb) < 100_000
    with pytest.raises(UnreadablePdfError):
        read_boleto(bomb)


@pytest.mark.parametrize("style", [0, 1, 2])
def test_every_style_reads_back_with_its_line_valid(style: int) -> None:
    spec = _spec(style=style)
    rendered = render_boleto(spec)
    fields, findings = read_boleto(rendered.pdf)
    assert findings == ()
    assert fields is not None
    assert fields.digitable_line == rendered.digitable_line
    assert fields.data.amount == Decimal("1234.56")
    assert fields.data.due_date == date(2018, 3, 4)
