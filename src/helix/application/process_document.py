"""Use case: a received or corrected document through reading, rules, reconciliation, payables.

Called by the worker as its step. Everything the step decides is returned as one StepResult,
which the queue commits atomically under the worker's lease, so a crash or a replay never
leaves half a document processed nor duplicates a payable.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Engine

from helix.adapters.db.documents import documents_in, registered_business_keys
from helix.adapters.db.extractions import latest_extraction
from helix.adapters.db.orders import load_orders
from helix.adapters.db.payables import payables_of_order, taken_boleto_ids
from helix.adapters.db.queue import DocumentMove, StepResult
from helix.application.reconcile_boleto import (
    match_validated_boleto,
    payable_candidates,
    reconcile_boleto,
)
from helix.application.reconcile_nfe import order_lookup, reconcile_nfe
from helix.application.worker import Step, StepFailedError
from helix.domain.audit import Action, EntityKind
from helix.domain.document import (
    UNMATCHED_BOLETO_REASON,
    Document,
    DocumentFormat,
    DocumentKind,
    DocumentState,
    Finding,
)
from helix.domain.extraction import (
    Extraction,
    ExtractionSource,
    boleto_to_fields,
    confirmation_needed,
    invoice_to_fields,
    parse_boleto,
    parse_invoice,
)
from helix.domain.matching import BoletoFields
from helix.domain.money import ZERO_TOLERANCE
from helix.domain.payable import Payable, PayableState
from helix.domain.rules.boleto import validate_boleto
from helix.domain.rules.nfe import InvoiceFields
from helix.domain.transition import Transition

NfeReader = Callable[[bytes], tuple[InvoiceFields | None, tuple[Finding, ...]]]
BoletoReader = Callable[[bytes], tuple[BoletoFields | None, tuple[Finding, ...]]]


@dataclass(frozen=True, slots=True)
class ScannedReader[T]:
    """AI reader of a scanned document: `read(content, correlation_id)` plus the prompt and model
    versions its extraction is recorded with (docs/domain.md, Extração)."""

    read: Callable[[bytes, str], tuple[T | None, tuple[Finding, ...]]]
    prompt_version: str
    model: str


@dataclass(frozen=True, slots=True)
class Readers:
    """Readers by document kind (ADR-0008): NF-e XML and native PDF (boleto, DANFE) by code; a
    PDF without a text layer is scanned and goes to the AI reader (data to validate, I2)."""

    nfe_xml: NfeReader
    boleto_pdf: BoletoReader
    danfe_pdf: NfeReader
    boleto_scanned: ScannedReader[BoletoFields] | None = None
    danfe_scanned: ScannedReader[InvoiceFields] | None = None
    has_text_layer: Callable[[bytes], bool] = lambda _: True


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
        if document.state is DocumentState.EXTRACTED:
            return self._from_extraction(document, at)
        content = (self.storage_dir / document.content_hash).read_bytes()
        extracted = document.extraction_succeeded(at)
        lead = (extracted.action,)
        if document.kind is DocumentKind.NFE and document.format is DocumentFormat.XML:
            invoice, problems = self.readers.nfe_xml(content)
            extraction = self._parsed(document, invoice_to_fields(invoice) if invoice else None, at)
            return self._nfe(extracted.entity, lead, invoice, problems, extraction, at)
        if document.kind is DocumentKind.NFE and document.format is DocumentFormat.PDF:
            r = self.readers
            invoice, problems, ai = self._read_pdf(document, content, r.danfe_pdf, r.danfe_scanned)
            as_dict = invoice_to_fields(invoice) if invoice else None
            extraction = self._parsed(document, as_dict, at, ai)
            return self._nfe(extracted.entity, lead, invoice, problems, extraction, at)
        if document.kind is DocumentKind.BOLETO and document.format is DocumentFormat.PDF:
            r = self.readers
            fields, findings, ai_boleto = self._read_pdf(
                document, content, r.boleto_pdf, r.boleto_scanned
            )
            as_dict = boleto_to_fields(fields) if fields else None
            extraction = self._parsed(document, as_dict, at, ai_boleto)
            return self._boleto(extracted.entity, lead, fields, findings, extraction, at)
        raise StepFailedError(f"no reader yet for {document.kind} {document.format}")

    def _read_pdf[T](
        self,
        document: Document,
        content: bytes,
        native: Callable[[bytes], tuple[T | None, tuple[Finding, ...]]],
        scanned: ScannedReader[T] | None,
    ) -> tuple[T | None, tuple[Finding, ...], ScannedReader[T] | None]:
        """Read by code or by AI (ADR-0008); the third value is the AI reader, when it was used."""
        if scanned is not None and not self.readers.has_text_layer(content):
            return *scanned.read(content, document.id), scanned
        return *native(content), None

    def _from_extraction(self, document: Document, at: datetime) -> StepResult:
        """A corrected document goes back to the rules on its latest extraction (ADR-0015)."""
        latest = latest_extraction(self.engine, document.id)
        if latest is None:
            raise StepFailedError(f"document {document.id}: extracted without an extraction")
        if document.kind is DocumentKind.NFE:
            invoice = parse_invoice(latest.fields)
            return self._nfe(document, (), invoice, (), None, at, latest.source)
        boleto = parse_boleto(latest.fields)
        return self._boleto(document, (), boleto, validate_boleto(boleto), None, at)

    def _parsed(
        self,
        document: Document,
        fields: dict[str, Any] | None,
        at: datetime,
        scanned: ScannedReader[Any] | None = None,
    ) -> Extraction | None:
        if fields is None:
            return None
        latest = latest_extraction(self.engine, document.id)
        version = 1 if latest is None else latest.version + 1
        if scanned is None:
            return Extraction(document.id, version, fields, ExtractionSource.PARSER, at)
        return Extraction(
            document.id,
            version,
            fields,
            ExtractionSource.LLM,
            at,
            prompt_version=scanned.prompt_version,
            model=scanned.model,
        )

    def _nfe(
        self,
        document: Document,
        lead: tuple[Action, ...],
        invoice: InvoiceFields | None,
        problems: tuple[Finding, ...],
        extraction: Extraction | None,
        at: datetime,
        source: ExtractionSource = ExtractionSource.PARSER,
    ) -> StepResult:
        keys = registered_business_keys(self.engine)
        find = order_lookup(load_orders(self.engine))
        origin = extraction.source if extraction else source
        confirmation = confirmation_needed(origin, invoice) if invoice else ()
        outcome = reconcile_nfe(
            document, invoice, problems, find, keys, at, self.tolerance, confirmation
        )
        actions = (*lead, *_of(outcome.actions, EntityKind.DOCUMENT))
        if invoice is None or outcome.document.state is not DocumentState.RECONCILED:
            return StepResult(outcome.document, actions, extraction=extraction)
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
            extraction=extraction,
        )

    def _match_waiting_boletos(
        self, current: dict[str, Payable], keys: set[str], at: datetime
    ) -> tuple[list[tuple[Payable, Transition[Payable]]], list[DocumentMove]]:
        """Boletos VALIDATED before their NF-e are re-evaluated now (docs/domain.md)."""
        moves: list[tuple[Payable, Transition[Payable]]] = []
        doc_moves: list[DocumentMove] = []
        lines, taken = set(keys), taken_boleto_ids(self.engine)
        for boleto in documents_in(self.engine, DocumentKind.BOLETO, DocumentState.VALIDATED):
            latest = latest_extraction(self.engine, boleto.id)
            if latest is None:
                continue
            fields = parse_boleto(latest.fields)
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
        for boleto in documents_in(self.engine, DocumentKind.BOLETO, DocumentState.EXCEPTION):
            if [(f.code, f.reason) for f in boleto.findings] != [("C02", UNMATCHED_BOLETO_REASON)]:
                continue
            latest = latest_extraction(self.engine, boleto.id)
            if latest is None or not payable_candidates(
                parse_boleto(latest.fields), current.values()
            ):
                continue
            reopened = boleto.reopen_unmatched(at)
            doc_moves.append(DocumentMove(boleto, reopened))
        return moves, doc_moves

    def _boleto(
        self,
        document: Document,
        lead: tuple[Action, ...],
        fields: BoletoFields | None,
        findings: tuple[Finding, ...],
        extraction: Extraction | None,
        at: datetime,
    ) -> StepResult:
        payables = payables_of_order(self.engine, fields.order_id) if fields else []
        outcome = reconcile_boleto(
            document,
            fields,
            findings,
            payables,
            registered_business_keys(self.engine),
            taken_boleto_ids(self.engine),
            at,
            self.tolerance,
        )
        actions = (*lead, *_of(outcome.actions, EntityKind.DOCUMENT))
        if outcome.payable is None or fields is None:
            return StepResult(outcome.document, actions, extraction=extraction)
        source = next(p for p in payables if p.id == outcome.payable.id)
        matched = Transition(outcome.payable, _of(outcome.actions, EntityKind.PAYABLE)[0])
        return StepResult(
            outcome.document,
            actions,
            business_key=fields.digitable_line,
            payable_moves=((source, matched), *self._auto_decide([outcome.payable], at)),
            extraction=extraction,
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
