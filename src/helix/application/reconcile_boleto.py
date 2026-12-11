"""Use case: validate an extracted boleto and match it with its payable (I5, I6, C02, C03)."""

from collections.abc import Iterable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from helix.domain.audit import Action
from helix.domain.document import (
    UNMATCHED_BOLETO_REASON,
    Document,
    DocumentKind,
    DocumentState,
    Finding,
)
from helix.domain.errors import InvariantViolationError
from helix.domain.matching import BoletoFields, boleto_matches_installment
from helix.domain.money import ZERO_TOLERANCE
from helix.domain.payable import Payable, PayableState
from helix.domain.rules.nfe import ERROR


@dataclass(frozen=True, slots=True)
class BoletoOutcome:
    document: Document
    payable: Payable | None
    actions: tuple[Action, ...]


def reconcile_boleto(
    document: Document,
    fields: BoletoFields | None,
    extraction_findings: tuple[Finding, ...],
    payables: Iterable[Payable],
    registered_lines: AbstractSet[str],
    taken_boleto_ids: AbstractSet[str],
    at: datetime,
    tolerance: Decimal = ZERO_TOLERANCE,
) -> BoletoOutcome:
    """Extracted boleto -> validated -> reconciled with exactly one payable, or exception.

    The payable is found by beneficiary, order and installment number (the boleto's document
    number); amount and due date are then checked by I5, so a divergent boleto is an
    exception instead of silently matching another installment. A validated boleto that
    matches no payable goes straight to exception (C02, docs/domain.md).
    """
    if document.kind is not DocumentKind.BOLETO:
        raise InvariantViolationError("reconcile_boleto requires a boleto document")
    if extraction_findings or fields is None:
        failed = document.validation_failed(extraction_findings, at)
        return BoletoOutcome(failed.entity, None, (failed.action,))
    validated = document.validation_passed(at)
    outcome = match_validated_boleto(
        validated.entity, fields, payables, registered_lines, taken_boleto_ids, at, tolerance
    )
    return BoletoOutcome(outcome.document, outcome.payable, (validated.action, *outcome.actions))


def payable_candidates(fields: BoletoFields, payables: Iterable[Payable]) -> list[Payable]:
    return [
        p
        for p in payables
        if p.supplier_cnpj == fields.data.beneficiary_cnpj
        and p.order_id == fields.order_id
        and p.installment.number == fields.installment_number
    ]


def match_validated_boleto(
    document: Document,
    fields: BoletoFields,
    payables: Iterable[Payable],
    registered_lines: AbstractSet[str],
    taken_boleto_ids: AbstractSet[str],
    at: datetime,
    tolerance: Decimal = ZERO_TOLERANCE,
) -> BoletoOutcome:
    """VALIDATED boleto -> reconciled with exactly one payable, or exception.

    Also re-evaluates a boleto left VALIDATED by an earlier version (docs/domain.md).
    """
    if document.kind is not DocumentKind.BOLETO or document.state is not DocumentState.VALIDATED:
        raise InvariantViolationError("match_validated_boleto requires a validated boleto")
    data = fields.data
    candidates = payable_candidates(fields, payables)
    findings: tuple[Finding, ...] = ()
    if fields.digitable_line in registered_lines:
        findings = (Finding("C03", ERROR, "linha digitável já registrada"),)
    elif not candidates:
        findings = (Finding("C02", ERROR, UNMATCHED_BOLETO_REASON),)
    elif len(candidates) > 1:
        findings = (Finding("C02", ERROR, "mais de um título para este boleto (I6)"),)
    else:
        payable = candidates[0]
        if payable.state is not PayableState.AWAITING_BOLETO:
            findings = (Finding("C02", ERROR, f"o título {payable.id} já tem boleto (I6)"),)
        elif not boleto_matches_installment(
            data, payable.supplier_cnpj, payable.installment, tolerance
        ):
            findings = (
                Finding(
                    "C02",
                    ERROR,
                    f"boleto de {data.amount} com vencimento em {data.due_date} "
                    f"difere da duplicata de {payable.installment.amount} "
                    f"com vencimento em {payable.installment.due_date} (I5)",
                ),
            )
    if findings:
        failed = document.reconciliation_failed(findings, at)
        return BoletoOutcome(failed.entity, None, (failed.action,))
    matched = payable.match_boleto(document, data, taken_boleto_ids, at, tolerance)
    reconciled = document.reconciled(at)
    return BoletoOutcome(reconciled.entity, matched.entity, (reconciled.action, matched.action))
