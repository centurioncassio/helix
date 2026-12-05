"""Payable persistence: births and state-guarded transitions, each with its action (I11)."""

from collections.abc import Sequence

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from helix.adapters.db.audit import record_action
from helix.adapters.db.models import PayableRow
from helix.domain.audit import Action
from helix.domain.matching import Installment
from helix.domain.payable import Payable, PayableState
from helix.domain.transition import Transition


class StalePayableError(Exception):
    """The payable is no longer in the state the transition started from."""


def _to_row(p: Payable) -> PayableRow:
    return PayableRow(
        id=p.id,
        nfe_id=p.nfe_id,
        supplier_cnpj=p.supplier_cnpj,
        order_id=p.order_id,
        installment_number=p.installment.number,
        due_date=p.installment.due_date,
        amount=p.installment.amount,
        state=p.state.value,
        boleto_id=p.boleto_id,
        corrected_by=sorted(p.corrected_by),
    )


def _to_domain(r: PayableRow) -> Payable:
    return Payable(
        id=r.id,
        supplier_cnpj=r.supplier_cnpj,
        order_id=r.order_id,
        nfe_id=r.nfe_id,
        installment=Installment(r.installment_number, r.due_date, r.amount),
        state=PayableState(r.state),
        boleto_id=r.boleto_id,
        corrected_by=frozenset(r.corrected_by),
    )


def save_payables(engine: Engine, births: Sequence[tuple[Payable, Action]]) -> None:
    """Insert the payables of one NF-e and their birth actions in a single transaction."""
    with Session(engine) as session, session.begin():
        for payable, action in births:
            session.add(_to_row(payable))
            record_action(session, action, correlation_id=payable.nfe_id)


def load_payable(engine: Engine, payable_id: str) -> Payable | None:
    with Session(engine) as session:
        row = session.get(PayableRow, payable_id)
        return None if row is None else _to_domain(row)


def load_payables_of(engine: Engine, nfe_id: str) -> list[Payable]:
    with Session(engine) as session:
        rows = session.scalars(
            select(PayableRow)
            .where(PayableRow.nfe_id == nfe_id)
            .order_by(PayableRow.installment_number)
        )
        return [_to_domain(r) for r in rows]


def commit_payable_transition(
    engine: Engine, source: Payable, transition: Transition[Payable]
) -> None:
    """Write the new state and its action atomically, only if the state is still `source`'s."""
    p = transition.entity
    stmt = (
        update(PayableRow)
        .where(PayableRow.id == p.id, PayableRow.state == source.state.value)
        .values(state=p.state.value, boleto_id=p.boleto_id, corrected_by=sorted(p.corrected_by))
    )
    with Session(engine) as session, session.begin():
        if session.execute(stmt).rowcount != 1:  # type: ignore[attr-defined]  # CursorResult
            raise StalePayableError(f"payable {p.id}: not in state {source.state}")
        record_action(session, transition.action, correlation_id=p.nfe_id)


def list_payables(engine: Engine, state: PayableState | None = None) -> list[Payable]:
    """The payables schedule, by due date; optionally only one state."""
    stmt = select(PayableRow).order_by(PayableRow.due_date, PayableRow.id)
    if state is not None:
        stmt = stmt.where(PayableRow.state == state.value)
    with Session(engine) as session:
        return [_to_domain(r) for r in session.scalars(stmt)]
