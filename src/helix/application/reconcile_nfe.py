"""Use case: validate an extracted NF-e, reconcile it with its order and create its payables."""

from collections.abc import Callable, Iterable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from helix.domain.audit import Action
from helix.domain.document import Document, DocumentKind, Finding
from helix.domain.errors import InvariantViolationError
from helix.domain.money import ZERO_TOLERANCE
from helix.domain.payable import Payable
from helix.domain.rules.nfe import InvoiceFields, Order, reconcile_invoice, validate_invoice

OrderLookup = Callable[[str], Order | None]


@dataclass(frozen=True, slots=True)
class NfeOutcome:
    document: Document
    payables: tuple[Payable, ...]
    actions: tuple[Action, ...]


def order_lookup(orders: Iterable[Order]) -> OrderLookup:
    """Find the order whose id starts with the NF-e reference (`xPed` holds at most 15 chars).

    An ambiguous prefix returns None, so the NF-e goes to exception instead of a guessed order.
    """
    catalog = tuple(orders)

    def find(reference: str) -> Order | None:
        if not reference:
            return None
        matches = [o for o in catalog if o.order_id.startswith(reference)]
        return matches[0] if len(matches) == 1 else None

    return find


def reconcile_nfe(
    document: Document,
    invoice: InvoiceFields | None,
    extraction_findings: tuple[Finding, ...],
    find_order: OrderLookup,
    registered_keys: AbstractSet[str],
    at: datetime,
    tolerance: Decimal = ZERO_TOLERANCE,
    confirmation: tuple[Finding, ...] = (),
) -> NfeOutcome:
    """Extracted NF-e -> validated -> reconciled -> one payable per installment (I3, I4, C01).

    `confirmation` is what a human still has to confirm: it bars the NF-e even if every rule passes.
    """
    if document.kind is not DocumentKind.NFE:
        raise InvariantViolationError("reconcile_nfe requires an NF-e document")
    findings = extraction_findings + (validate_invoice(invoice, tolerance) if invoice else ())
    if findings or invoice is None:
        failed = document.validation_failed(findings + confirmation, at)
        return NfeOutcome(failed.entity, (), (failed.action,))
    validated = document.validation_passed(at)
    order = find_order(invoice.order_reference or "")
    findings = reconcile_invoice(invoice, order, registered_keys, tolerance) + confirmation
    if findings or order is None:
        failed = validated.entity.reconciliation_failed(findings, at)
        return NfeOutcome(failed.entity, (), (validated.action, failed.action))
    reconciled = validated.entity.reconciled(at)
    births = [
        Payable.from_installment(
            f"{document.id}-{i.number}",
            reconciled.entity,
            order.supplier_cnpj,
            order.order_id,
            i,
            at,
        )
        for i in invoice.installments
    ]
    return NfeOutcome(
        reconciled.entity,
        tuple(b.entity for b in births),
        (validated.action, reconciled.action, *(b.action for b in births)),
    )
