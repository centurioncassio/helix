"""FEBRABAN collection boleto as a native PDF with a text layer, 3 bank styles (ADR-0007, ADR-0008).

The check digits are computed here, independently of the domain validator, so the reader's
DV check is a real test of the generator (ADR-0007). The PDF is written by hand (one page,
standard Helvetica, ASCII text) so the bytes are deterministic and no new dependency is needed.
The styles change position, order and size of the printed fields, never their labels, so the
native-PDF reader keeps working on all of them.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from helix.generator.identity import VERTEX_CNPJ, VERTEX_NAME, Supplier

_FATOR_BASE = date(1997, 10, 7)
# FEBRABAN reset: factor 9999 ran out on 2025-02-21; 2025-02-22 is factor 1000 again.
_FATOR_NEW_BASE = date(2025, 2, 22)
_FATOR_CYCLE_DAYS = 9000
STYLES = 3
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
    style: int = 0  # visual layout, 0 to STYLES - 1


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
    """FEBRABAN due-date factor: days since 1997-10-07 up to 9999, then days since the new
    base 2025-02-22 plus 1000, repeating every 9000 days."""
    if due < _FATOR_NEW_BASE:
        return (due - _FATOR_BASE).days
    return (due - _FATOR_NEW_BASE).days % _FATOR_CYCLE_DAYS + 1000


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


Row = tuple[int, int, int, str]


def boleto_rows(spec: BoletoSpec, line: str) -> list[Row]:
    """The printed text of a boleto as (x, y, font size, ASCII text), in the spec's style."""
    s = spec.supplier
    printed = format_line(line)
    fields = [
        "Local de pagamento: pagavel em qualquer banco ate o vencimento",
        f"Beneficiario: {s.name}",
        f"CNPJ do beneficiario: {format_cnpj(s.cnpj)}",
        f"Vencimento: {spec.due_date:%d/%m/%Y}",
        f"Valor do documento: R$ {spec.amount:.2f}",
        f"Data do documento: {spec.document_date:%d/%m/%Y}",
        f"Numero do documento: {spec.document_number}",
        f"Pedido: {spec.order_id}",
        f"Pagador: {VERTEX_NAME} | CNPJ {format_cnpj(VERTEX_CNPJ)}",
    ]
    notice = "Documento ficticio, gerado para demonstracao (Helix)."
    if spec.style == 0:
        rows = [(40, 800, 12, f"{s.bank_name} | {s.bank_code}-9 | {printed}")]
        y = [770, 750, 735, 715, 700, 685, 670, 655, 635]
        rows += [(40, yy, 9, text) for yy, text in zip(y, fields, strict=True)]
        return [*rows, (40, 600, 9, notice), (40, 560, 10, f"Linha digitavel: {printed}")]
    if spec.style == 1:
        # Bank receipt at the top, payment slip below with the values in a right column.
        rows = [
            (40, 805, 14, f"{s.bank_code}-9  {s.bank_name}"),
            (40, 788, 8, "RECIBO DO PAGADOR"),
            (40, 772, 8, fields[8]),
            (40, 760, 8, fields[1]),
            (40, 735, 8, notice),
            (40, 700, 14, f"{s.bank_code}-9"),
            (110, 700, 11, f"Linha digitavel: {printed}"),
            (40, 680, 8, fields[0]),
            (40, 665, 8, fields[2]),
            (40, 650, 8, fields[6]),
            (40, 635, 8, fields[7]),
            (360, 680, 9, fields[3]),
            (360, 665, 9, fields[4]),
            (360, 650, 9, fields[5]),
            (40, 610, 8, "FICHA DE COMPENSACAO - autenticacao mecanica"),
        ]
        return rows
    # Style 2: compact slip, digitable line first, payer before beneficiary.
    rows = [
        (300, 815, 8, f"Banco {s.bank_name}"),
        (40, 800, 10, f"Linha digitavel: {printed}"),
        (40, 780, 10, f"{s.bank_code}-9"),
        (40, 760, 7, fields[8]),
        (40, 750, 7, fields[1]),
        (40, 740, 7, fields[2]),
        (40, 725, 7, fields[3]),
        (200, 725, 7, fields[4]),
        (40, 715, 7, fields[5]),
        (200, 715, 7, fields[6]),
        (40, 705, 7, fields[7]),
        (40, 690, 7, fields[0]),
        (40, 675, 7, notice),
    ]
    return rows


def render_boleto(spec: BoletoSpec) -> BoletoResult:
    s = spec.supplier
    line = digitable_line(s.bank_code, spec.due_date, spec.amount, spec.free_field)
    return BoletoResult(_pdf(boleto_rows(spec, line)), line)
