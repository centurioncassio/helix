"""Versioned extractions (ADR-0015): append-only writes and the latest version per document."""

from collections.abc import Collection
from typing import Any

from sqlalchemy import Engine, func, select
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


def latest_fields(engine: Engine, document_ids: Collection[str]) -> dict[str, dict[str, Any]]:
    """Fields of the latest version per document, in one query; no extraction = no entry."""
    last = (
        select(ExtractionRow.document_id, func.max(ExtractionRow.version).label("version"))
        .where(ExtractionRow.document_id.in_(document_ids))
        .group_by(ExtractionRow.document_id)
        .subquery()
    )
    stmt = select(ExtractionRow.document_id, ExtractionRow.fields).join(
        last,
        (ExtractionRow.document_id == last.c.document_id)
        & (ExtractionRow.version == last.c.version),
    )
    with Session(engine) as session:
        return {document_id: fields for document_id, fields in session.execute(stmt)}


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
