"""Read model for the title -> documents -> trail chain (issue #17)."""

from dataclasses import dataclass

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from helix.adapters.db.models import ActionRow, DocumentRow, PayableRow


@dataclass(frozen=True, slots=True)
class StoredDocument:
    id: str
    kind: str
    content_hash: str
    events: int


@dataclass(frozen=True, slots=True)
class PayableLinks:
    payable_id: str
    payable_events: int
    nfe_id: str
    nfe: StoredDocument | None
    boleto_id: str | None
    boleto: StoredDocument | None


def load_payable_links(engine: Engine) -> list[PayableLinks]:
    with Session(engine) as s:
        events = {
            entity_id: n
            for entity_id, n in s.execute(
                select(ActionRow.entity_id, func.count()).group_by(ActionRow.entity_id)
            )
        }

        def doc(doc_id: str | None) -> StoredDocument | None:
            row = None if doc_id is None else s.get(DocumentRow, doc_id)
            if row is None:
                return None
            return StoredDocument(row.id, row.kind, row.content_hash, events.get(row.id, 0))

        return [
            PayableLinks(
                p.id,
                events.get(p.id, 0),
                p.nfe_id,
                doc(p.nfe_id),
                p.boleto_id,
                doc(p.boleto_id),
            )
            for p in s.scalars(select(PayableRow).order_by(PayableRow.id))
        ]
