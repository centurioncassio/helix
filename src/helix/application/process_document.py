"""Use case: one received document through reading, rules, reconciliation and payables (I11).

Called by the worker as its step. Everything the step decides is returned as one StepResult,
which the queue commits atomically under the worker's lease, so a crash or a replay never
leaves half a document processed nor duplicates a payable.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import Engine

from helix.adapters.db.documents import documents_in, registered_business_keys
from helix.adapters.db.orders import load_orders
from helix.adapters.db.payables import payables_of_order, taken_boleto_ids
from helix.adapters.db.queue import DocumentMove, StepResult
from helix.application.reconcile_boleto import match_validated_boleto, reconcile_boleto
from helix.application.reconcile_nfe import order_lookup, reconcile_nfe
from helix.application.worker import Step, StepFailedError
from helix.domain.audit import Action, EntityKind
from helix.domain.document import Document, DocumentFormat, DocumentKind, DocumentState, Finding
from helix.domain.matching import BoletoFields
from helix.domain.money import ZERO_TOLERANCE
from helix.domain.payable import Payable, PayableState
from helix.domain.rules.nfe import InvoiceFields
from helix.domain.transition import Transition

NfeReader = Callable[[bytes], tuple[InvoiceFields | None, tuple[Finding, ...]]]
BoletoReader = Callable[[bytes], tuple[BoletoFields | None, tuple[Finding, ...]]]


@dataclass(frozen=True, slots=True)
class Readers:
    """Deterministic readers by document kind (ADR-0008): NF-e XML and native-PDF boleto."""

    nfe_xml: NfeReader
    boleto_pdf: BoletoReader


@dataclass(frozen=True, slots=True)
class Processor:
    engine: Engine
    storage_dir: Path
    readers: Readers
    limit: Decimal
    tolerance: Decimal = ZERO_TOLERANCE

    def step(self) -> Step:
        return self.process

    def process(self, document: Document, at: datetime) -> StepResult:
        content = (self.storage_dir / document.content_hash).read_bytes()
        if document.kind is DocumentKind.NFE and document.format is DocumentFormat.XML:
            return self._nfe(document, content, at)
        if document.kind is DocumentKind.BOLETO and document.format is DocumentFormat.PDF:
            return self._boleto(document, content, at)
        raise StepFailedError(f"no reader yet for {document.kind} {document.format}")

    def _nfe(self, document: Document, content: bytes, at: datetime) -> StepResult:
        invoice, problems = self.readers.nfe_xml(content)
        extracted = document.extraction_succeeded(at)
        keys = registered_business_keys(self.engine)
        find = order_lookup(load_orders(self.engine))
        outcome = reconcile_nfe(extracted.entity, invoice, problems, find, keys, at, self.tolerance)
        actions = (extracted.action, *_of(outcome.actions, EntityKind.DOCUMENT))
        if invoice is None or outcome.document.state is not DocumentState.RECONCILED:
            return StepResult(outcome.document, actions)
        births = tuple(
            Transition(p, a)
            for p, a in zip(outcome.payables, _of(outcome.actions, EntityKind.PAYABLE), strict=True)
        )
        current = {p.id: p for p in outcome.payables}
        moves, doc_moves = self._match_waiting_boletos(current, keys, at)
        moves += self._auto_decide(current.values(), at)
        return StepResult(
            outcome.document,
            actions,
            business_key=invoice.access_key,
            births=births,
            payable_moves=tuple(moves),
            document_moves=tuple(doc_moves),
        )

    def _match_waiting_boletos(
        self, current: dict[str, Payable], keys: set[str], at: datetime
    ) -> tuple[list[tuple[Payable, Transition[Payable]]], list[DocumentMove]]:
        """Boletos VALIDATED before their NF-e are re-evaluated now (docs/domain.md)."""
        moves: list[tuple[Payable, Transition[Payable]]] = []
        doc_moves: list[DocumentMove] = []
        lines, taken = set(keys), taken_boleto_ids(self.engine)
        for boleto in documents_in(self.engine, DocumentKind.BOLETO, DocumentState.VALIDATED):
            stored = (self.storage_dir / boleto.content_hash).read_bytes()
            fields, _ = self.readers.boleto_pdf(stored)
            if fields is None:
                continue
            res = match_validated_boleto(
                boleto, fields, current.values(), lines, taken, at, self.tolerance
            )
            if not res.actions:
                continue
            key = None
            if res.payable is not None:
                moves.append((current[res.payable.id], Transition(res.payable, res.actions[-1])))
                current[res.payable.id] = res.payable
                lines.add(fields.digitable_line)
                taken.add(boleto.id)
                key = fields.digitable_line
            doc_moves.append(DocumentMove(boleto, Transition(res.document, res.actions[0]), key))
        return moves, doc_moves

    def _boleto(self, document: Document, content: bytes, at: datetime) -> StepResult:
        fields, findings = self.readers.boleto_pdf(content)
        extracted = document.extraction_succeeded(at)
        payables = payables_of_order(self.engine, fields.order_id) if fields else []
        outcome = reconcile_boleto(
            extracted.entity,
            fields,
            findings,
            payables,
            registered_business_keys(self.engine),
            taken_boleto_ids(self.engine),
            at,
            self.tolerance,
        )
        actions = (extracted.action, *_of(outcome.actions, EntityKind.DOCUMENT))
        if outcome.payable is None or fields is None:
            return StepResult(outcome.document, actions)
        source = next(p for p in payables if p.id == outcome.payable.id)
        matched = Transition(outcome.payable, _of(outcome.actions, EntityKind.PAYABLE)[0])
        return StepResult(
            outcome.document,
            actions,
            business_key=fields.digitable_line,
            payable_moves=((source, matched), *self._auto_decide([outcome.payable], at)),
        )

    def _auto_decide(
        self, payables: Iterable[Payable], at: datetime
    ) -> list[tuple[Payable, Transition[Payable]]]:
        """I7: every payable made READY by this step is decided by the system or sent on."""
        return [
            (p, p.auto_decide(self.limit, at)) for p in payables if p.state is PayableState.READY
        ]


def _of(actions: tuple[Action, ...], entity: EntityKind) -> tuple[Action, ...]:
    return tuple(a for a in actions if a.entity is entity)
