"""Extraction entity (docs/domain.md, ADR-0015): versioned, append-only fields of a document."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from helix.domain.document import DocumentKind
from helix.domain.errors import InvariantViolationError
from helix.domain.matching import BoletoData, BoletoFields, Installment
from helix.domain.rules.nfe import InvoiceFields

Fields = Mapping[str, Any]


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


def human_extraction(
    document_id: str, version: int, fields: Fields, user_id: str, kind: DocumentKind, at: datetime
) -> Extraction:
    """A human correction: the fields must still parse as a valid document of its kind."""
    parse_fields(kind, fields)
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
    value = Decimal(_str(fields, key))
    if not value.is_finite():
        raise ValueError(f"{key} must be finite")
    return value


def _invoice(fields: Fields) -> InvoiceFields:
    reference = fields.get("order_reference")
    if reference is not None and not isinstance(reference, str):
        raise ValueError("order_reference must be a string or null")
    raw = fields["installments"]
    if not isinstance(raw, list):
        raise ValueError("installments must be a list")
    issued_at = datetime.fromisoformat(_str(fields, "issued_at"))
    if issued_at.tzinfo is None:
        raise ValueError("issued_at must be timezone-aware")
    return InvoiceFields(
        issuer_cnpj=_str(fields, "issuer_cnpj"),
        recipient_cnpj=_str(fields, "recipient_cnpj"),
        number=_str(fields, "number"),
        series=_str(fields, "series"),
        access_key=_str(fields, "access_key"),
        issued_at=issued_at,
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
