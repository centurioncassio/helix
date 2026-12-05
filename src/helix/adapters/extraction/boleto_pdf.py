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

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from helix.adapters.ingestion.upload import MAX_BYTES, MAX_PDF_PAGES
from helix.domain.document import Finding
from helix.domain.matching import BoletoData
from helix.domain.rules.check_digits import (
    decode_digitable_line,
    is_valid_cnpj,
    is_valid_digitable_line,
)
from helix.domain.rules.nfe import ERROR

_LINE = re.compile(r"(?<!\d)(\d{5}\.?\d{5}\s*\d{5}\.?\d{6}\s*\d{5}\.?\d{6}\s*\d\s*\d{14})(?!\d)")
_CNPJ = re.compile(r"CNPJ do beneficiario:\s*([0-9A-Z./-]{14,18})")
_DUE = re.compile(r"Vencimento:\s*(\d{2})/(\d{2})/(\d{4})")
_AMOUNT = re.compile(r"Valor do documento:\s*R\$\s*(\d+\.\d{2})")
_DOC_DATE = re.compile(r"Data do documento:\s*(\d{2})/(\d{2})/(\d{4})")
_DOC_NUMBER = re.compile(r"Numero do documento:\s*(\d+)/(\S+)")
_ORDER = re.compile(r"Pedido:\s*([0-9a-f]{32})")


class UnreadablePdfError(ValueError):
    """The PDF was refused before extraction (oversize, too many pages, unreadable)."""


@dataclass(frozen=True, slots=True)
class BoletoFields:
    digitable_line: str
    data: BoletoData
    order_id: str
    installment_number: str


def _finding(code: str, reason: str) -> Finding:
    return Finding(code, ERROR, reason)


def pdf_text(data: bytes) -> str:
    """Text layer of a bounded PDF (T2)."""
    if len(data) > MAX_BYTES:
        raise UnreadablePdfError("PDF larger than the upload limit")
    try:
        reader = PdfReader(io.BytesIO(data))
        if len(reader.pages) > MAX_PDF_PAGES:
            raise UnreadablePdfError("PDF has too many pages")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PdfReadError, ValueError, KeyError, RecursionError) as exc:
        if isinstance(exc, UnreadablePdfError):
            raise
        raise UnreadablePdfError("PDF could not be read") from exc


def _date(match: re.Match[str]) -> date:
    return date(int(match.group(3)), int(match.group(2)), int(match.group(1)))


def _printed_matches_line(text: str, data: BoletoData) -> tuple[Finding, ...]:
    """R05: printed amount and due date equal the ones encoded in the digitable line."""
    due, amount = _DUE.search(text), _AMOUNT.search(text)
    findings = []
    if amount is None or Decimal(amount.group(1)) != data.amount:
        findings.append(_finding("R05", f"printed amount differs from the line's {data.amount}"))
    if due is None or _date(due) != data.due_date:
        findings.append(
            _finding("R05", f"printed due date differs from the line's {data.due_date}")
        )
    return tuple(findings)


def read_boleto(data: bytes) -> tuple[BoletoFields | None, tuple[Finding, ...]]:
    """Extract and check the boleto fields; any missing or invalid field is a finding."""
    text = pdf_text(data)
    lines = {re.sub(r"\D", "", m) for m in _LINE.findall(text)}
    cnpj = _CNPJ.search(text)
    doc_date = _DOC_DATE.search(text)
    doc_number = _DOC_NUMBER.search(text)
    order = _ORDER.search(text)
    findings: list[Finding] = []
    if len(lines) != 1:
        findings.append(_finding("R08", f"expected one digitable line, found {len(lines)}"))
    elif not is_valid_digitable_line(next(iter(lines))):
        findings.append(_finding("R04", "digitable line has invalid check digits"))
    cleaned_cnpj = re.sub(r"[./-]", "", cnpj.group(1)) if cnpj else ""
    if not cnpj:
        findings.append(_finding("R08", "beneficiary CNPJ missing"))
    elif not is_valid_cnpj(cleaned_cnpj):
        findings.append(_finding("R01", f"beneficiary CNPJ {cleaned_cnpj!r} is invalid"))
    for name, match in (("document date", doc_date), ("document number", doc_number)):
        if match is None:
            findings.append(_finding("R08", f"{name} missing"))
    if order is None:
        findings.append(_finding("R08", "order reference missing"))
    if findings or not (doc_date and doc_number and order):
        return None, tuple(findings)
    line = next(iter(lines))
    decoded = decode_digitable_line(line, _date(doc_date))
    if decoded.due_date is None:
        return None, (_finding("R08", "digitable line carries no due date"),)
    data_ = BoletoData(cleaned_cnpj, decoded.amount, decoded.due_date)
    printed = _printed_matches_line(text, data_)
    if printed:
        return None, printed
    return BoletoFields(line, data_, order.group(1), doc_number.group(2)), ()
