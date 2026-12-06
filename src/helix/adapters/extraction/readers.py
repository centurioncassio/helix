"""The readers wired for the worker (ADR-0008): code for XML and native PDF, AI for scans."""

from helix.adapters.extraction.boleto_pdf import UnreadablePdfError, pdf_text, read_boleto
from helix.adapters.extraction.llm.extractor import BOLETO_PROMPT, read_scanned_boleto
from helix.adapters.extraction.llm.provider import LLMProvider, provider_from_env
from helix.adapters.extraction.nfe_xml import read_nfe, to_invoice
from helix.application.process_document import Readers, ScannedBoletoReader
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


def scanned_reader(provider: LLMProvider) -> ScannedBoletoReader:
    def read(data: bytes, correlation_id: str) -> tuple[BoletoFields | None, tuple[Finding, ...]]:
        return read_scanned_boleto(data, provider, correlation_id)

    return ScannedBoletoReader(read, BOLETO_PROMPT, provider.model)


def default_readers() -> Readers:
    return Readers(
        nfe_xml=read_nfe_invoice,
        boleto_pdf=read_boleto,
        boleto_scanned=scanned_reader(provider_from_env()),
        has_text_layer=has_text_layer,
    )
