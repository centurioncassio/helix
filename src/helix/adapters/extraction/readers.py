"""The readers wired for the worker (ADR-0008): code for XML and native PDF, AI for scans."""

from helix.adapters.extraction.boleto_pdf import UnreadablePdfError, pdf_text, read_boleto
from helix.adapters.extraction.danfe_pdf import read_danfe
from helix.adapters.extraction.llm.extractor import (
    BOLETO_PROMPT,
    DANFE_PROMPT,
    read_scanned_boleto,
    read_scanned_danfe,
)
from helix.adapters.extraction.llm.provider import LLMProvider, provider_from_env
from helix.adapters.extraction.nfe_xml import read_nfe, to_invoice
from helix.application.process_document import Readers, ScannedReader
from helix.domain.document import Finding
from helix.domain.matching import BoletoFields
from helix.domain.rules.nfe import InvoiceFields


def read_nfe_invoice(data: bytes) -> tuple[InvoiceFields | None, tuple[Finding, ...]]:
    return to_invoice(read_nfe(data))


def has_text_layer(data: bytes) -> bool:
    """A PDF with text is native; an unreadable one stays with the native reader's findings."""
    try:
        return bool(pdf_text(data).strip())
    except UnreadablePdfError:
        return True


def scanned_reader(provider: LLMProvider) -> ScannedReader[BoletoFields]:
    def read(data: bytes, correlation_id: str) -> tuple[BoletoFields | None, tuple[Finding, ...]]:
        return read_scanned_boleto(data, provider, correlation_id)

    return ScannedReader(read, BOLETO_PROMPT, provider.model)


def scanned_danfe_reader(provider: LLMProvider) -> ScannedReader[InvoiceFields]:
    def read(data: bytes, correlation_id: str) -> tuple[InvoiceFields | None, tuple[Finding, ...]]:
        return read_scanned_danfe(data, provider, correlation_id)

    return ScannedReader(read, DANFE_PROMPT, provider.model)


def default_readers() -> Readers:
    provider = provider_from_env()
    return Readers(
        nfe_xml=read_nfe_invoice,
        boleto_pdf=read_boleto,
        danfe_pdf=read_danfe,
        boleto_scanned=scanned_reader(provider),
        danfe_scanned=scanned_danfe_reader(provider),
        has_text_layer=has_text_layer,
    )
