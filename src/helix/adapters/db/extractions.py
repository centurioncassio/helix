"""Versioned extractions (ADR-0015): append-only writes and the latest version per document."""

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from helix.adapters.db.models import ExtractionRow
from helix.domain.extraction import Extraction, ExtractionSource


def insert_extraction(session: Session, extraction: Extraction) -> None:
    session.add(
        ExtractionRow(
            document_id=extraction.document_id,
            version=extraction.version,
            fields=dict(extraction.fields),
            source=extraction.source.value,
            prompt_version=extraction.prompt_version,
            model=extraction.model,
            created_at=extraction.created_at,
            created_by=extraction.created_by,
        )
    )


def latest_extraction(engine: Engine, document_id: str) -> Extraction | None:
    with Session(engine) as session:
        stmt = (
            select(ExtractionRow)
            .where(ExtractionRow.document_id == document_id)
            .order_by(ExtractionRow.version.desc())
            .limit(1)
        )
        row = session.scalars(stmt).first()
        if row is None:
            return None
        return Extraction(
            document_id=row.document_id,
            version=row.version,
            fields=row.fields,
            source=ExtractionSource(row.source),
            created_at=row.created_at,
            created_by=row.created_by,
            prompt_version=row.prompt_version,
            model=row.model,
        )
