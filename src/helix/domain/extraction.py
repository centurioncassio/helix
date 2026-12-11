"""Extraction entity (docs/domain.md, ADR-0015): versioned, append-only fields of a document."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from helix.domain.document import CONFIRMATION_REQUIRED, DocumentFormat, DocumentKind, Finding
from helix.domain.errors import InvariantViolationError
from helix.domain.matching import BoletoData, BoletoFields, Installment
from helix.domain.money import require_money
from helix.domain.rules.nfe import (
    ERROR,
    InvoiceFields,
    IssueMoment,
    check_installment_numbers,
)

Fields = Mapping[str, Any]
_DATE_ONLY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_PRINTED_WITH_SEPARATORS = frozenset(
    {"access_key", "issuer_cnpj", "recipient_cnpj", "beneficiary_cnpj", "digitable_line"}
)
_REQUIRED = {
    DocumentKind.NFE: (
        "access_key",
        "issuer_cnpj",
        "recipient_cnpj",
        "number",
        "series",
        "issued_at",
        "total",
        "items_total",
        "order_reference",
        "installments",
    ),
    DocumentKind.BOLETO: (
        "digitable_line",
        "beneficiary_cnpj",
        "amount",
        "due_date",
        "order_id",
        "installment_number",
    ),
}
_REQUIRED_INSTALLMENT = ("number", "due_date", "amount")


class ExtractionSource(StrEnum):
    PARSER = "parser"
    LLM = "llm"
    HUMAN = "human"


@dataclass(frozen=True, slots=True)
class Extraction:
    document_id: str
    version: int
    fields: Fields
    source: ExtractionSource
    created_at: datetime
    created_by: str | None = None
    prompt_version: str | None = None
    model: str | None = None

    def __post_init__(self) -> None:
        if self.version < 1:
            raise InvariantViolationError("extraction version starts at 1")
        if not self.fields:
            raise InvariantViolationError("an extraction needs fields")
        is_llm = self.source is ExtractionSource.LLM
        if is_llm != (self.prompt_version is not None and self.model is not None):
            raise InvariantViolationError("prompt and model versions exist only for LLM output")
        if (self.source is ExtractionSource.HUMAN) != (self.created_by is not None):
            raise InvariantViolationError("a human extraction records who made it, only it")
        object.__setattr__(self, "fields", MappingProxyType(dict(self.fields)))


DANFE_WITHOUT_INSTALLMENTS = "duplicatas ausentes na DANFE"


def confirmation_needed(source: ExtractionSource, invoice: InvoiceFields) -> tuple[Finding, ...]:
    """No rule can confirm the due dates an AI read in a DANFE, so a human does (ADR-0009, #88).

    Depends only on who produced the latest extraction: reprocessing never releases the NF-e.
    """
    if source is not ExtractionSource.LLM:
        return ()
    read = "; ".join(
        f"{i.number} vence em {i.due_date}, valor {i.amount}" for i in invoice.installments
    )
    return (Finding(CONFIRMATION_REQUIRED, ERROR, f"confira as duplicatas lidas por IA: {read}"),)


def require_confirmed_installments(latest: Extraction | None, patch: Fields) -> None:
    """The first human version of an NF-e read by AI must state its installments, even unchanged;
    otherwise fixing another field would release due dates that nobody checked."""
    if latest is None or latest.source is not ExtractionSource.LLM:
        return
    if "installments" in latest.fields and "installments" not in patch:
        raise InvariantViolationError("confirm or correct the installments read by AI")


def typed_fields(patch: Fields) -> dict[str, Any]:
    """Typed values without outer spaces; CNPJ, access key and digitable line without separators.

    The rules and the duplicate check (C03) compare these codes as bare digits, but a human types
    them as the document prints them.
    """
    return {name: _typed(name, value) for name, value in patch.items()}


def _typed(name: str, value: Any) -> Any:
    if isinstance(value, str):
        return re.sub(r"[\s./-]", "", value) if name in _PRINTED_WITH_SEPARATORS else value.strip()
    if name == "installments" and isinstance(value, list):
        return [typed_fields(row) if isinstance(row, dict) else row for row in value]
    return value


def _missing(kind: DocumentKind, format: DocumentFormat, fields: Fields) -> list[str]:
    """Required fields absent or blank. Only an XML may lack the order: the rules report it."""

    def blank(value: object) -> bool:
        return value is None or (isinstance(value, str) and not value.strip())

    missing = [
        name
        for name in _REQUIRED[kind]
        if blank(fields.get(name))
        and not (name == "order_reference" and format is DocumentFormat.XML)
    ]
    rows = fields.get("installments") if kind is DocumentKind.NFE else None
    for n, row in enumerate(rows if isinstance(rows, list) else [], start=1):
        if isinstance(row, dict):
            missing += [f"installment {n} {i}" for i in _REQUIRED_INSTALLMENT if blank(row.get(i))]
    return missing


def human_extraction(
    document_id: str,
    version: int,
    fields: Fields,
    user_id: str,
    kind: DocumentKind,
    format: DocumentFormat,
    at: datetime,
) -> Extraction:
    """A human correction: the fields must be complete and parse as a document of its kind.

    Also the only way in for a document whose reading was refused: the human types every field.
    The issue keeps the precision of the source: an XML has date and time, a DANFE only the date.
    A DANFE needs installments: without them it would reconcile with no payable and block its XML.
    """
    missing = _missing(kind, format, fields)
    if missing:
        raise InvariantViolationError(f"missing required fields: {', '.join(missing)}")
    parsed = parse_fields(kind, fields)
    if isinstance(parsed, InvoiceFields):
        has_time = isinstance(parsed.issued_at, datetime)
        if has_time != (format is DocumentFormat.XML):
            expected = "date and time" if format is DocumentFormat.XML else "the date only"
            raise InvariantViolationError(f"issued_at of an NF-e {format} must have {expected}")
        if format is not DocumentFormat.XML and not parsed.installments:
            raise InvariantViolationError(DANFE_WITHOUT_INSTALLMENTS)
        numbering = check_installment_numbers(parsed)
        if numbering:
            raise InvariantViolationError("; ".join(f.reason for f in numbering))
    return Extraction(document_id, version, fields, ExtractionSource.HUMAN, at, created_by=user_id)


def invoice_to_fields(invoice: InvoiceFields) -> dict[str, Any]:
    return {
        "issuer_cnpj": invoice.issuer_cnpj,
        "recipient_cnpj": invoice.recipient_cnpj,
        "number": invoice.number,
        "series": invoice.series,
        "access_key": invoice.access_key,
        "issued_at": invoice.issued_at.isoformat(),
        "total": str(invoice.total),
        "items_total": str(invoice.items_total),
        "order_reference": invoice.order_reference,
        "installments": [
            {"number": i.number, "due_date": i.due_date.isoformat(), "amount": str(i.amount)}
            for i in invoice.installments
        ],
    }


def boleto_to_fields(boleto: BoletoFields) -> dict[str, Any]:
    return {
        "digitable_line": boleto.digitable_line,
        "beneficiary_cnpj": boleto.data.beneficiary_cnpj,
        "amount": str(boleto.data.amount),
        "due_date": boleto.data.due_date.isoformat(),
        "order_id": boleto.order_id,
        "installment_number": boleto.installment_number,
    }


def parse_fields(kind: DocumentKind, fields: Fields) -> InvoiceFields | BoletoFields:
    """Stored or corrected fields back to the typed fields the rules read; invalid is refused."""
    return parse_invoice(fields) if kind is DocumentKind.NFE else parse_boleto(fields)


def parse_invoice(fields: Fields) -> InvoiceFields:
    return _guarded(DocumentKind.NFE, lambda: _invoice(fields))


def parse_boleto(fields: Fields) -> BoletoFields:
    return _guarded(DocumentKind.BOLETO, lambda: _boleto(fields))


def _guarded[T](kind: DocumentKind, parse: Callable[[], T]) -> T:
    try:
        return parse()
    except (KeyError, TypeError, ValueError, InvalidOperation, AttributeError) as exc:
        raise InvariantViolationError(f"invalid {kind} fields: {type(exc).__name__} {exc}") from exc


def _str(fields: Fields, key: str) -> str:
    value = fields[key]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _money(fields: Fields, key: str) -> Decimal:
    text = _str(fields, key)
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"{key} {text!r} must be a number like 1234.56") from exc
    return require_money(value, key)


def _issued_at(fields: Fields) -> IssueMoment:
    """`YYYY-MM-DD` stays a date (DANFE); anything else must be a timezone-aware datetime."""
    text = _str(fields, "issued_at")
    if _DATE_ONLY.fullmatch(text):
        return date.fromisoformat(text)
    issued_at = datetime.fromisoformat(text)
    if issued_at.tzinfo is None:
        raise ValueError("issued_at must be timezone-aware")
    return issued_at


def _invoice(fields: Fields) -> InvoiceFields:
    reference = fields.get("order_reference")
    if reference is not None and not isinstance(reference, str):
        raise ValueError("order_reference must be a string or null")
    raw = fields["installments"]
    if not isinstance(raw, list):
        raise ValueError("installments must be a list")
    return InvoiceFields(
        issuer_cnpj=_str(fields, "issuer_cnpj"),
        recipient_cnpj=_str(fields, "recipient_cnpj"),
        number=_str(fields, "number"),
        series=_str(fields, "series"),
        access_key=_str(fields, "access_key"),
        issued_at=_issued_at(fields),
        total=_money(fields, "total"),
        items_total=_money(fields, "items_total"),
        order_reference=reference,
        installments=tuple(
            Installment(
                number=_str(i, "number"),
                due_date=date.fromisoformat(_str(i, "due_date")),
                amount=_money(i, "amount"),
            )
            for i in raw
        ),
    )


def _boleto(fields: Fields) -> BoletoFields:
    return BoletoFields(
        digitable_line=_str(fields, "digitable_line"),
        data=BoletoData(
            beneficiary_cnpj=_str(fields, "beneficiary_cnpj"),
            amount=_money(fields, "amount"),
            due_date=date.fromisoformat(_str(fields, "due_date")),
        ),
        order_id=_str(fields, "order_id"),
        installment_number=_str(fields, "installment_number"),
    )
