"""FEBRABAN collection boleto as a native PDF with a text layer, one style (ADR-0007, ADR-0008).

The check digits are computed here, independently of the domain validator, so the reader's
DV check is a real test of the generator (ADR-0007). The PDF is written by hand (one page,
standard Helvetica, ASCII text) so the bytes are deterministic and no new dependency is needed.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from helix.generator.identity import VERTEX_CNPJ, VERTEX_NAME, Supplier

_FATOR_BASE = date(1997, 10, 7)
_CURRENCY_REAL = "9"


@dataclass(frozen=True)
class BoletoSpec:
    """Everything printed on one boleto; error injection mutates a spec before rendering."""

    supplier: Supplier
    amount: Decimal
    due_date: date
    document_date: date
    document_number: str
    order_id: str
    free_field: str  # 25 digits chosen by the (fictitious) bank


@dataclass(frozen=True)
class BoletoResult:
    pdf: bytes
    digitable_line: str  # 47 digits, unformatted


def _mod10(digits: str) -> str:
    total = 0
    for i, d in enumerate(reversed(digits)):
        product = int(d) * (2 if i % 2 == 0 else 1)
        total += product // 10 + product % 10
    return str((10 - total % 10) % 10)


def _barcode_dv(barcode_without_dv: str) -> str:
    total = sum(int(d) * (2 + i % 8) for i, d in enumerate(reversed(barcode_without_dv)))
    dv = 11 - total % 11
    return "1" if dv in (0, 10, 11) else str(dv)


def due_factor(due: date) -> int:
    """FEBRABAN due-date factor; after 9999 it restarts at 1000 (cycle of 9000 days)."""
    days = (due - _FATOR_BASE).days
    return days if days <= 9999 else (days - 1000) % 9000 + 1000


def digitable_line(bank_code: str, due: date, amount: Decimal, free_field: str) -> str:
    """The 47-digit line: three fields with mod-10 DVs, the barcode DV, factor and amount."""
    cents = int(amount.scaleb(2))
    if len(bank_code) != 3 or len(free_field) != 25 or not 0 <= cents < 10**10:
        raise ValueError("bank code, free field or amount out of the FEBRABAN layout")
    tail = f"{due_factor(due):04d}{cents:010d}"
    head = bank_code + _CURRENCY_REAL
    general = _barcode_dv(head + tail + free_field)
    f1 = head + free_field[:5]
    f2 = free_field[5:15]
    f3 = free_field[15:25]
    return f1 + _mod10(f1) + f2 + _mod10(f2) + f3 + _mod10(f3) + general + tail


def format_line(line: str) -> str:
    return (
        f"{line[0:5]}.{line[5:10]} {line[10:15]}.{line[15:21]} "
        f"{line[21:26]}.{line[26:32]} {line[32]} {line[33:47]}"
    )


def format_cnpj(cnpj: str) -> str:
    return f"{cnpj[0:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:14]}"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf(lines: list[tuple[int, int, int, str]]) -> bytes:
    """A one-page PDF; each line is (x, y, font size, ASCII text)."""
    stream = "".join(
        f"BT /F1 {size} Tf {x} {y} Td ({_escape(text)}) Tj ET\n" for x, y, size, text in lines
    ).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def render_boleto(spec: BoletoSpec) -> BoletoResult:
    s = spec.supplier
    line = digitable_line(s.bank_code, spec.due_date, spec.amount, spec.free_field)
    printed = format_line(line)
    rows = [
        (40, 800, 12, f"{s.bank_name} | {s.bank_code}-9 | {printed}"),
        (40, 770, 9, "Local de pagamento: pagavel em qualquer banco ate o vencimento"),
        (40, 750, 9, f"Beneficiario: {s.name}"),
        (40, 735, 9, f"CNPJ do beneficiario: {format_cnpj(s.cnpj)}"),
        (40, 715, 9, f"Vencimento: {spec.due_date:%d/%m/%Y}"),
        (40, 700, 9, f"Valor do documento: R$ {spec.amount:.2f}"),
        (40, 685, 9, f"Data do documento: {spec.document_date:%d/%m/%Y}"),
        (40, 670, 9, f"Numero do documento: {spec.document_number}"),
        (40, 655, 9, f"Pedido: {spec.order_id}"),
        (40, 635, 9, f"Pagador: {VERTEX_NAME} | CNPJ {format_cnpj(VERTEX_CNPJ)}"),
        (40, 600, 9, "Documento ficticio, gerado para demonstracao (Helix)."),
        (40, 560, 10, f"Linha digitavel: {printed}"),
    ]
    return BoletoResult(_pdf(rows), line)
