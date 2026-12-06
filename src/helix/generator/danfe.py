"""DANFE PDF from the same NF-e XML, via brazilfiscalreport (ADR-0007)."""

from datetime import UTC, datetime

from brazilfiscalreport.danfe import Danfe

_FIXED_DATE = datetime(2026, 1, 1, tzinfo=UTC)


def render_danfe(xml: str) -> bytes:
    """The DANFE of `xml`; the PDF creation date is fixed so the bytes are reproducible."""
    danfe = Danfe(xml)
    danfe.set_creation_date(_FIXED_DATE)
    return bytes(danfe.output())
