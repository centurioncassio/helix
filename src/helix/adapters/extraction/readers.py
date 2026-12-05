"""The deterministic readers wired for the worker (ADR-0008)."""

from helix.adapters.extraction.boleto_pdf import read_boleto
from helix.adapters.extraction.nfe_xml import read_nfe, to_invoice
from helix.application.process_document import Readers
from helix.domain.document import Finding
from helix.domain.rules.nfe import InvoiceFields


def read_nfe_invoice(data: bytes) -> tuple[InvoiceFields | None, tuple[Finding, ...]]:
    return to_invoice(read_nfe(data))


def default_readers() -> Readers:
    return Readers(nfe_xml=read_nfe_invoice, boleto_pdf=read_boleto)
