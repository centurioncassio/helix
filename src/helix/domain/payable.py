"""Payable (titulo a pagar) aggregate and its state machine (docs/domain.md)."""

from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from helix.domain.audit import Action, ActionKind, EntityKind, Role, User
from helix.domain.document import Document, DocumentKind, DocumentState
from helix.domain.errors import IllegalTransitionError, InvariantViolationError
from helix.domain.matching import BoletoData, Installment, boleto_matches_installment
from helix.domain.money import ZERO_TOLERANCE, require_money
from helix.domain.transition import Transition


class PayableState(StrEnum):
    AWAITING_BOLETO = "awaiting_boleto"
    READY = "ready"
    APPROVED = "approved"
    AWAITING_APPROVAL = "awaiting_approval"
    REFUSED = "refused"
    EXPORTED = "exported"
    CANCELLED = "cancelled"


P = PayableState
PAYABLE_TRANSITIONS: frozenset[tuple[PayableState, PayableState]] = frozenset(
    {
        (P.AWAITING_BOLETO, P.READY),
        (P.READY, P.APPROVED),
        (P.READY, P.AWAITING_APPROVAL),
        (P.AWAITING_APPROVAL, P.APPROVED),
        (P.AWAITING_APPROVAL, P.REFUSED),
        (P.APPROVED, P.EXPORTED),
        (P.AWAITING_BOLETO, P.CANCELLED),
    }
)


def ensure_payable_transition(source: PayableState, target: PayableState) -> None:
    if (source, target) not in PAYABLE_TRANSITIONS:
        raise IllegalTransitionError(f"payable: {source} -> {target}")


@dataclass(frozen=True, slots=True)
class Payable:
    id: str
    supplier_cnpj: str
    order_id: str
    nfe_id: str
    installment: Installment
    state: PayableState = PayableState.AWAITING_BOLETO
    boleto_id: str | None = None
    corrected_by: frozenset[str] = frozenset()

    @property
    def amount(self) -> Decimal:
        return self.installment.amount

    @staticmethod
    def from_installment(
        id: str,
        nfe: Document,
        supplier_cnpj: str,
        order_id: str,
        installment: Installment,
        at: datetime,
    ) -> Transition[Payable]:
        """I3: a payable is born only from an installment of a reconciled NF-e."""
        if nfe.kind is not DocumentKind.NFE or nfe.state is not DocumentState.RECONCILED:
            raise InvariantViolationError("payable requires a reconciled NF-e (I3)")
        payable = Payable(
            id=id,
            supplier_cnpj=supplier_cnpj,
            order_id=order_id,
            nfe_id=nfe.id,
            installment=installment,
            corrected_by=nfe.corrected_by,
        )
        return Transition(payable, _action(payable, None, ActionKind.SYSTEM, at))

    def match_boleto(
        self,
        boleto: Document,
        data: BoletoData,
        taken_boleto_ids: AbstractSet[str],
        at: datetime,
        tolerance: Decimal = ZERO_TOLERANCE,
    ) -> Transition[Payable]:
        """I5 and I6: three-way match with a validated boleto not used by another payable."""
        self._require(P.AWAITING_BOLETO)
        if boleto.kind is not DocumentKind.BOLETO or boleto.state is not DocumentState.VALIDATED:
            raise InvariantViolationError("only a validated boleto can be matched (I5)")
        if boleto.id in taken_boleto_ids:
            raise InvariantViolationError("boleto already matched to another payable (I6)")
        if not boleto_matches_installment(data, self.supplier_cnpj, self.installment, tolerance):
            raise InvariantViolationError("boleto does not match the installment (I5)")
        return self._move(
            P.READY,
            ActionKind.SYSTEM,
            at,
            boleto_id=boleto.id,
            corrected_by=self.corrected_by | boleto.corrected_by,
        )

    def auto_decide(self, limit: Decimal, at: datetime) -> Transition[Payable]:
        """I7: system approves up to the limit with no correction; otherwise a human decides."""
        require_money(limit, "limit")
        self._require(P.READY)
        if self.amount <= limit and not self.corrected_by:
            return self._move(P.APPROVED, ActionKind.SYSTEM, at)
        return self._move(P.AWAITING_APPROVAL, ActionKind.SYSTEM, at)

    def approve(self, user: User, limit: Decimal, at: datetime) -> Transition[Payable]:
        """I8 (authority limit) and I9 (segregation of duties)."""
        require_money(limit, "limit")
        self._require(P.AWAITING_APPROVAL)
        if user.role is Role.ANALYST and self.amount > limit:
            raise InvariantViolationError("analyst may approve only up to the limit (I8)")
        if user.id in self.corrected_by:
            raise InvariantViolationError("who corrected a document cannot approve it (I9)")
        return self._move(P.APPROVED, ActionKind.APPROVE, at, user=user)

    def refuse(self, user: User, reason: str, at: datetime) -> Transition[Payable]:
        self._require(P.AWAITING_APPROVAL)
        return self._move(P.REFUSED, ActionKind.REFUSE, at, user=user, reason=reason)

    def export(self, at: datetime) -> Transition[Payable]:
        self._require(P.APPROVED)
        return self._move(P.EXPORTED, ActionKind.SYSTEM, at)

    def cancel(self, nfe: Document, at: datetime) -> Transition[Payable]:
        """The payable is cancelled when its NF-e is rejected."""
        self._require(P.AWAITING_BOLETO)
        if nfe.id != self.nfe_id or nfe.state is not DocumentState.REJECTED:
            raise InvariantViolationError("cancel requires this payable's NF-e to be rejected")
        return self._move(P.CANCELLED, ActionKind.SYSTEM, at)

    def _require(self, source: PayableState) -> None:
        if self.state is not source:
            raise IllegalTransitionError(f"payable: operation not allowed from {self.state}")

    def _move(
        self,
        target: PayableState,
        kind: ActionKind,
        at: datetime,
        *,
        user: User | None = None,
        reason: str | None = None,
        boleto_id: str | None = None,
        corrected_by: frozenset[str] | None = None,
    ) -> Transition[Payable]:
        ensure_payable_transition(self.state, target)
        payable = replace(
            self,
            state=target,
            boleto_id=self.boleto_id if boleto_id is None else boleto_id,
            corrected_by=self.corrected_by if corrected_by is None else corrected_by,
        )
        return Transition(payable, _action(payable, self.state, kind, at, user, reason))


def _action(
    payable: Payable,
    source: PayableState | None,
    kind: ActionKind,
    at: datetime,
    user: User | None = None,
    reason: str | None = None,
) -> Action:
    return Action(
        entity=EntityKind.PAYABLE,
        entity_id=payable.id,
        kind=kind,
        from_state=source,
        to_state=payable.state,
        at=at,
        user=user,
        reason=reason,
    )
