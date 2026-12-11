"""Scanned-document extractors by AI (ADR-0008, ADR-0012): the answer is data to validate (I2).

The model's JSON passes a strict Pydantic schema (T6) and then the same code checks as the
native reader (ADR-0009). A schema failure or an unavailable model is a finding, so the
document goes to the exception queue; nothing is approved by failure (I12).
"""

import logging
import re
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from helix.adapters.extraction.boleto_pdf import RawBoleto, check_boleto
from helix.adapters.extraction.danfe_pdf import RawDanfe, check_danfe
from helix.adapters.extraction.llm.provider import LLMProvider, LLMRequest, LLMUnavailableError
from helix.domain.document import Finding
from helix.domain.matching import BoletoFields
from helix.domain.rules.nfe import ERROR, InvoiceFields
from helix.logging import log_event

PROMPTS_DIR = Path(__file__).resolve().parents[5] / "prompts"
BOLETO_PROMPT = "boleto_v1"
DANFE_PROMPT = "danfe_v2"

_log = logging.getLogger("helix.extraction.llm")


class BoletoExtraction(BaseModel):
    """What the model may answer: these fields only, each in its exact format, or null."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    digitable_line: str | None = Field(pattern=r"^\d{47}$")
    beneficiary_cnpj: str | None = Field(pattern=r"^[0-9A-Z]{12}\d{2}$")
    amount: str | None = Field(pattern=r"^\d{1,12}\.\d{2}$")
    due_date: str | None = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    document_date: str | None = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    document_number: str | None = Field(pattern=r"^\d{1,9}/\d{1,4}$")
    order_id: str | None = Field(pattern=r"^[0-9a-f]{32}$")

    def to_raw(self) -> RawBoleto:
        installment = self.document_number.split("/")[1] if self.document_number else None
        return RawBoleto(
            lines=frozenset({self.digitable_line}) if self.digitable_line else frozenset(),
            cnpj=self.beneficiary_cnpj,
            document_date=date.fromisoformat(self.document_date) if self.document_date else None,
            installment=installment,
            order_id=self.order_id,
            printed_amount=Decimal(self.amount) if self.amount else None,
            printed_due=date.fromisoformat(self.due_date) if self.due_date else None,
        )


# Gemini's responseSchema (OpenAPI subset); kept beside the Pydantic model it mirrors.
BOLETO_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        name: {"type": "STRING", "nullable": True} for name in BoletoExtraction.model_fields
    },
    "required": list(BoletoExtraction.model_fields),
}


Money = Annotated[str, Field(pattern=r"^\d{1,12}\.\d{2}$")]
IsoDate = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
PrintedCnpj = Annotated[
    str, Field(pattern=r"^[0-9A-Z]{2}\.[0-9A-Z]{3}\.[0-9A-Z]{3}/[0-9A-Z]{4}-\d{2}$")
]


def _unpunctuated(value: str | None) -> str | None:
    return None if value is None else re.sub(r"[ ./-]", "", value)


class DanfeInstallment(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    number: str | None = Field(pattern=r"^\d{3}$")
    due_date: IsoDate | None
    amount: Money | None


class DanfeExtraction(BaseModel):
    """What the model may answer for a DANFE; the sums are done by code, never by the model."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    # As printed, separators included: asked to join the 44 digits, the model drops zeros (#88).
    access_key: str | None = Field(pattern=r"^\d{4}( \d{4}){10}$")
    issuer_cnpj: PrintedCnpj | None
    recipient_cnpj: PrintedCnpj | None
    number: str | None = Field(pattern=r"^\d{1,9}$")
    series: str | None = Field(pattern=r"^\d{1,3}$")
    issue_date: IsoDate | None
    total: Money | None
    freight: Money | None
    insurance: Money | None
    discount: Money | None
    other_expenses: Money | None
    ipi: Money | None
    icms_st: Money | None
    order_reference: str | None = Field(pattern=r"^[0-9a-f]{32}$")
    item_totals: list[Money | None] = Field(max_length=990)  # NF-e 4.00: up to 990 items
    installments: list[DanfeInstallment] = Field(max_length=120)  # and up to 120 duplicatas

    def _items_total(self) -> Decimal | None:
        added = (self.freight, self.insurance, self.other_expenses, self.ipi, self.icms_st)
        parts = [Decimal(v) for v in (*self.item_totals, *added) if v is not None]
        if (
            not self.item_totals
            or self.discount is None
            or len(parts) != len(self.item_totals) + len(added)
        ):
            return None
        return sum(parts, Decimal(0)) - Decimal(self.discount)

    def to_raw(self) -> RawDanfe:
        """One illegible installment leaves the list incomplete, so none of them is used."""
        installments = tuple(
            (i.number, date.fromisoformat(i.due_date), Decimal(i.amount))
            for i in self.installments
            if i.number is not None and i.due_date is not None and i.amount is not None
        )
        return RawDanfe(
            access_key=_unpunctuated(self.access_key),
            issuer_cnpj=_unpunctuated(self.issuer_cnpj),
            recipient_cnpj=_unpunctuated(self.recipient_cnpj),
            number=str(int(self.number)) if self.number else None,
            series=str(int(self.series)) if self.series else None,
            issue_date=date.fromisoformat(self.issue_date) if self.issue_date else None,
            total=Decimal(self.total) if self.total else None,
            items_total=self._items_total(),
            order_reference=self.order_reference,
            installments=installments if len(installments) == len(self.installments) else (),
        )


_NULLABLE_STRING = {"type": "STRING", "nullable": True}
DANFE_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        **{name: _NULLABLE_STRING for name in DanfeExtraction.model_fields},
        "item_totals": {"type": "ARRAY", "items": _NULLABLE_STRING},
        "installments": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {name: _NULLABLE_STRING for name in DanfeInstallment.model_fields},
                "required": list(DanfeInstallment.model_fields),
            },
        },
    },
    "required": list(DanfeExtraction.model_fields),
}


@cache
def load_prompt(version: str) -> str:
    return (PROMPTS_DIR / f"{version}.md").read_text(encoding="utf-8")


def boleto_request(data: bytes) -> LLMRequest:
    return LLMRequest(
        prompt_version=BOLETO_PROMPT,
        instructions=load_prompt(BOLETO_PROMPT),
        response_schema=BOLETO_RESPONSE_SCHEMA,
        document=data,
        mime_type="application/pdf",
    )


def danfe_request(data: bytes) -> LLMRequest:
    return LLMRequest(
        prompt_version=DANFE_PROMPT,
        instructions=load_prompt(DANFE_PROMPT),
        response_schema=DANFE_RESPONSE_SCHEMA,
        document=data,
        mime_type="application/pdf",
    )


def _extract[T: (BoletoExtraction, DanfeExtraction)](
    request: LLMRequest, schema: type[T], provider: LLMProvider, correlation_id: str | None
) -> T:
    """Model answer validated by schema; raises LLMUnavailableError or ValidationError."""
    response = provider.generate(request, correlation_id)
    try:
        extraction = schema.model_validate_json(response.text)
        extraction.to_raw()  # impossible calendar dates fail here, still as a schema failure
    except ValueError as exc:
        log_event(
            _log,
            "llm_schema_failure",
            correlation_id,
            model=response.model,
            prompt_version=request.prompt_version,
            errors=len(exc.errors()) if isinstance(exc, ValidationError) else 1,
        )
        raise
    return extraction


def extract_boleto(
    data: bytes, provider: LLMProvider, correlation_id: str | None = None
) -> BoletoExtraction:
    return _extract(boleto_request(data), BoletoExtraction, provider, correlation_id)


def extract_danfe(
    data: bytes, provider: LLMProvider, correlation_id: str | None = None
) -> DanfeExtraction:
    return _extract(danfe_request(data), DanfeExtraction, provider, correlation_id)


def read_scanned_danfe(
    data: bytes, provider: LLMProvider, correlation_id: str | None = None
) -> tuple[InvoiceFields | None, tuple[Finding, ...]]:
    """Same contract as the native reader: typed fields for the rules, or findings."""
    try:
        extraction = extract_danfe(data, provider, correlation_id)
    except LLMUnavailableError as exc:
        return None, (Finding("R08", ERROR, f"extração por IA indisponível: {exc}"),)
    except ValueError:
        return None, (Finding("R08", ERROR, "resposta da IA fora do formato esperado"),)
    return check_danfe(extraction.to_raw())


def read_scanned_boleto(
    data: bytes, provider: LLMProvider, correlation_id: str | None = None
) -> tuple[BoletoFields | None, tuple[Finding, ...]]:
    """Same contract as the native reader: checked fields, or findings for the exception."""
    try:
        extraction = extract_boleto(data, provider, correlation_id)
    except LLMUnavailableError as exc:
        return None, (Finding("R08", ERROR, f"extração por IA indisponível: {exc}"),)
    except ValueError:
        return None, (Finding("R08", ERROR, "resposta da IA fora do formato esperado"),)
    return check_boleto(extraction.to_raw())
