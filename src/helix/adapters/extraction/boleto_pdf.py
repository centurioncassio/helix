"""Native-PDF boleto reader: text layer + check digits, no AI (ADR-0008 addendum, ADR-0009).

Amount and due date come from the digitable line itself, which is trusted only after its DVs
check; the beneficiary CNPJ is trusted only after its DVs check. The PDF is untrusted input:
size and page count are bounded before any text is extracted (T2).
"""

import io
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from pypdf import PageObject, PdfReader, apply_configuration

from helix.adapters.ingestion.upload import MAX_BYTES, MAX_PDF_PAGES
from helix.domain.document import Finding
from helix.domain.matching import BoletoData, BoletoFields
from helix.domain.rules.check_digits import (
    decode_digitable_line,
    is_valid_cnpj,
    is_valid_digitable_line,
)
from helix.domain.rules.nfe import ERROR

MAX_DECOMPRESSED_BYTES = 5_000_000  # per Flate stream; a boleto text layer is a few KB (T2)

_LINE = re.compile(r"(?<!\d)(\d{5}\.?\d{5}\s*\d{5}\.?\d{6}\s*\d{5}\.?\d{6}\s*\d\s*\d{14})(?!\d)")
_CNPJ = re.compile(r"CNPJ do beneficiario:\s*([0-9A-Z./-]{14,18})")
_DUE = re.compile(r"Vencimento:\s*(\d{2})/(\d{2})/(\d{4})")
_AMOUNT = re.compile(r"Valor do documento:\s*R\$\s*(\d+\.\d{2})")
_DOC_DATE = re.compile(r"Data do documento:\s*(\d{2})/(\d{2})/(\d{4})")
_DOC_NUMBER = re.compile(r"Numero do documento:\s*(\d+)/(\S+)")
_ORDER = re.compile(r"Pedido:\s*([0-9a-f]{32})")


class UnreadablePdfError(ValueError):
    """The PDF was refused before extraction (oversize, too many pages, unreadable)."""


def _finding(code: str, reason: str) -> Finding:
    return Finding(code, ERROR, reason)


def _inflate_form(form: Any, seen: set[int]) -> None:
    """Decode a Form XObject and, recursively, the Forms its resources reference."""
    if id(form) in seen:
        return
    seen.add(id(form))
    form.get_data()
    _inflate_resources(form.get("/Resources"), seen)


def _inflate_resources(resources: Any, seen: set[int]) -> None:
    if resources is None:
        return
    xobjects = resources.get_object().get("/XObject")
    if xobjects is None:
        return
    for ref in xobjects.get_object().values():
        xobject = ref.get_object()
        if xobject.get("/Subtype") == "/Form":
            _inflate_form(xobject, seen)


def _inflate_contents(page: PageObject) -> None:
    """Decode content streams and Form XObjects up front (extract_text swallows limit hits)."""
    contents = page.get("/Contents")
    if contents is not None:
        resolved = contents.get_object()
        for stream in resolved if isinstance(resolved, list) else [resolved]:
            stream.get_object().get_data()
    node: Any = page
    seen: set[int] = set()
    while node is not None:
        node = node.get_object()
        _inflate_resources(node.get("/Resources"), seen)
        node = node.get("/Parent")


def pdf_text(data: bytes) -> str:
    """Text layer of a bounded PDF (T2)."""
    if len(data) > MAX_BYTES:
        raise UnreadablePdfError("PDF larger than the upload limit")
    try:
        with apply_configuration(zlib_maximum_output_length=MAX_DECOMPRESSED_BYTES):
            reader = PdfReader(io.BytesIO(data))
            if len(reader.pages) > MAX_PDF_PAGES:
                raise UnreadablePdfError("PDF has too many pages")
            for page in reader.pages:
                _inflate_contents(page)
            return "\n".join(page.extract_text() or "" for page in reader.pages)
    except UnreadablePdfError:
        raise
    except Exception as exc:  # untrusted input: any parser failure refuses the PDF (fail closed)
        raise UnreadablePdfError("PDF could not be read") from exc


def _date(match: re.Match[str]) -> date:
    return date(int(match.group(3)), int(match.group(2)), int(match.group(1)))


@dataclass(frozen=True, slots=True)
class RawBoleto:
    """Boleto fields as read, before any check; None means the field was not found."""

    lines: frozenset[str]
    cnpj: str | None
    document_date: date | None
    installment: str | None
    order_id: str | None
    printed_amount: Decimal | None
    printed_due: date | None


def _printed_matches_line(raw: RawBoleto, data: BoletoData) -> tuple[Finding, ...]:
    """R05: printed amount and due date equal the ones encoded in the digitable line."""
    findings = []
    if raw.printed_amount is None or raw.printed_amount != data.amount:
        findings.append(
            _finding("R05", f"valor impresso difere do valor da linha digitável, {data.amount}")
        )
    if raw.printed_due is None or raw.printed_due != data.due_date:
        findings.append(
            _finding(
                "R05",
                f"vencimento impresso difere do vencimento da linha digitável, {data.due_date}",
            )
        )
    return tuple(findings)


def check_boleto(raw: RawBoleto) -> tuple[BoletoFields | None, tuple[Finding, ...]]:
    """Check read fields by code (ADR-0009), whatever the extractor; any failure is a finding."""
    findings: list[Finding] = []
    if len(raw.lines) != 1:
        findings.append(
            _finding("R08", f"esperada uma linha digitável, encontradas {len(raw.lines)}")
        )
    elif not is_valid_digitable_line(next(iter(raw.lines))):
        findings.append(_finding("R04", "linha digitável com dígitos verificadores inválidos"))
    cleaned_cnpj = re.sub(r"[./-]", "", raw.cnpj) if raw.cnpj else ""
    if not raw.cnpj:
        findings.append(_finding("R08", "CNPJ do beneficiário ausente"))
    elif not is_valid_cnpj(cleaned_cnpj):
        findings.append(_finding("R01", f"CNPJ do beneficiário {cleaned_cnpj!r} é inválido"))
    for name, value in (
        ("data do documento", raw.document_date),
        ("número do documento", raw.installment),
    ):
        if value is None:
            findings.append(_finding("R08", f"{name} ausente"))
    if raw.order_id is None:
        findings.append(_finding("R08", "referência do pedido ausente"))
    if findings or raw.document_date is None or raw.installment is None or raw.order_id is None:
        return None, tuple(findings)
    line = next(iter(raw.lines))
    decoded = decode_digitable_line(line, raw.document_date)
    if decoded.due_date is None:
        return None, (_finding("R08", "linha digitável sem vencimento"),)
    data_ = BoletoData(cleaned_cnpj, decoded.amount, decoded.due_date)
    printed = _printed_matches_line(raw, data_)
    if printed:
        return None, printed
    return BoletoFields(line, data_, raw.order_id, raw.installment), ()


def read_boleto(data: bytes) -> tuple[BoletoFields | None, tuple[Finding, ...]]:
    """Extract and check the boleto fields; any missing or invalid field is a finding."""
    text = pdf_text(data)
    cnpj = _CNPJ.search(text)
    doc_date = _DOC_DATE.search(text)
    doc_number = _DOC_NUMBER.search(text)
    order = _ORDER.search(text)
    due, amount = _DUE.search(text), _AMOUNT.search(text)
    raw = RawBoleto(
        lines=frozenset(re.sub(r"\D", "", m) for m in _LINE.findall(text)),
        cnpj=cnpj.group(1) if cnpj else None,
        document_date=_date(doc_date) if doc_date else None,
        installment=doc_number.group(2) if doc_number else None,
        order_id=order.group(1) if order else None,
        printed_amount=Decimal(amount.group(1)) if amount else None,
        printed_due=_date(due) if due else None,
    )
    return check_boleto(raw)
