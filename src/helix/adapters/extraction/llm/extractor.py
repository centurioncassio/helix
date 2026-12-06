"""Scanned-boleto extractor by AI (ADR-0008, ADR-0012): the answer is data to validate (I2).

The model's JSON passes a strict Pydantic schema (T6) and then the same code checks as the
native reader (ADR-0009). A schema failure or an unavailable model is a finding, so the
document goes to the exception queue; nothing is approved by failure (I12).
"""

import logging
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from helix.adapters.extraction.boleto_pdf import RawBoleto, check_boleto
from helix.adapters.extraction.llm.provider import LLMProvider, LLMRequest, LLMUnavailableError
from helix.domain.document import Finding
from helix.domain.matching import BoletoFields
from helix.domain.rules.nfe import ERROR
from helix.logging import log_event

PROMPTS_DIR = Path(__file__).resolve().parents[5] / "prompts"
BOLETO_PROMPT = "boleto_v1"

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


def extract_boleto(
    data: bytes, provider: LLMProvider, correlation_id: str | None = None
) -> BoletoExtraction:
    """Model answer validated by schema; raises LLMUnavailableError or ValidationError."""
    response = provider.generate(boleto_request(data), correlation_id)
    try:
        extraction = BoletoExtraction.model_validate_json(response.text)
        extraction.to_raw()  # impossible calendar dates fail here, still as a schema failure
    except ValueError as exc:
        log_event(
            _log,
            "llm_schema_failure",
            correlation_id,
            model=response.model,
            prompt_version=BOLETO_PROMPT,
            errors=len(exc.errors()) if isinstance(exc, ValidationError) else 1,
        )
        raise
    return extraction


def read_scanned_boleto(
    data: bytes, provider: LLMProvider, correlation_id: str | None = None
) -> tuple[BoletoFields | None, tuple[Finding, ...]]:
    """Same contract as the native reader: checked fields, or findings for the exception."""
    try:
        extraction = extract_boleto(data, provider, correlation_id)
    except LLMUnavailableError as exc:
        return None, (Finding("R08", ERROR, f"AI extraction unavailable: {exc}"),)
    except ValueError:
        return None, (Finding("R08", ERROR, "AI answer failed the schema"),)
    return check_boleto(extraction.to_raw())
