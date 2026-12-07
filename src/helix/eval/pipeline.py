"""The demo documents through the real path (upload -> worker -> rules -> payables), in a
throwaway SQLite, so the eval measures the decision the product would take (ADR-0012)."""

import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import DocumentRow, OrderRow, PayableRow, SupplierRow
from helix.adapters.ingestion.upload import ingest_upload
from helix.application.process_document import Processor, Readers
from helix.application.worker import RetryPolicy, run_once
from helix.domain.document import DocumentKind
from helix.generator.batch import DEFAULT_SEED
from helix.generator.identity import supplier_for

ROOT = Path(__file__).resolve().parents[3]
AT = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
LIMIT = Decimal("150.00")


@dataclass(frozen=True, slots=True)
class Decision:
    """What the product did with one uploaded file."""

    state: str
    codes: frozenset[str]
    resent: bool
    payable: tuple[str, str] | None  # (NF-e file name, amount) of the payable it matched
    births: tuple[tuple[str, str, str], ...] = ()  # (supplier, due date, amount) it created


def seed_truth_orders(session: Session, nfe_truths: Iterable[dict[str, Any]]) -> None:
    orders = {t["source_order"]["order_id"]: t["source_order"] for t in nfe_truths}
    for seller in sorted({o["seller_id"] for o in orders.values()}):
        sup = supplier_for(seller, DEFAULT_SEED)
        session.add(
            SupplierRow(
                seller_id=seller,
                cnpj=sup.cnpj,
                name=sup.name,
                state="SP",
                bank_code=sup.bank_code,
                bank_name=sup.bank_name,
            )
        )
    session.flush()
    for o in orders.values():
        session.add(
            OrderRow(
                order_id=o["order_id"],
                seller_id=o["seller_id"],
                purchased_at=datetime.fromisoformat(o["purchased_at"]),
                installments=1,
                expected_value=Decimal(o["expected_value"]),
            )
        )


def run_pipeline(
    nfe_truths: list[dict[str, Any]],
    uploads: list[tuple[str, bytes, DocumentKind]],
    readers: Readers,
) -> dict[str, Decision]:
    """Upload in the given order, drain the worker and return the decision per file name."""
    with tempfile.TemporaryDirectory(
        ignore_cleanup_errors=True
    ) as tmp:  # Windows: SQLite file lock
        url = f"sqlite:///{Path(tmp) / 'eval.db'}"
        config = Config(ROOT / "alembic.ini")
        config.set_main_option("script_location", str(ROOT / "migrations"))
        config.attributes["url"] = url
        command.upgrade(config, "head")
        engine = make_engine(url)
        storage = Path(tmp) / "storage"
        resent: set[str] = set()
        try:
            with Session(engine) as s, s.begin():
                seed_truth_orders(s, nfe_truths)
                for i, (name, data, kind) in enumerate(uploads):
                    if ingest_upload(
                        s, storage, data, name, kind, AT + timedelta(seconds=i)
                    ).resent:
                        resent.add(name)
            processor = Processor(engine, storage, readers, LIMIT)
            while run_once(engine, "eval", processor.step(), AT, RetryPolicy()) is not None:
                pass
            with Session(engine) as s:
                docs = {d.id: d for d in s.scalars(select(DocumentRow))}
                payables = list(s.scalars(select(PayableRow).order_by(PayableRow.id)))
                by_boleto = {p.boleto_id: p for p in payables if p.boleto_id}
        finally:
            engine.dispose()
    names = {d.id: d.original_name for d in docs.values()}
    out: dict[str, Decision] = {}
    for doc in docs.values():
        p = by_boleto.get(doc.id)
        out[doc.original_name] = Decision(
            doc.state,
            frozenset(f["code"] for f in doc.findings),
            False,
            (names[p.nfe_id], f"{p.amount:.2f}") if p else None,
            tuple(
                (b.supplier_cnpj, b.due_date.isoformat(), f"{b.amount:.2f}")
                for b in payables
                if b.nfe_id == doc.id
            ),
        )
    for name in resent:  # byte-identical resend: refused at upload as C03 (I1)
        out[name] = Decision("exception", frozenset({"C03"}), True, None)
    return out
