"""Payable persistence: births and state-guarded transitions, each with its action (I11)."""

from collections.abc import Sequence

from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from helix.adapters.db.audit import record_action
from helix.adapters.db.models import PayableRow
from helix.domain.audit import Action
from helix.domain.matching import Installment
from helix.domain.payable import Payable, PayableState
from helix.domain.transition import Transition


class StalePayableError(Exception):
    """The payable is no longer in the state the transition started from."""


class ConflictingPayableError(Exception):
    """The installment is already stored with different data: never silently discarded."""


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


def insert_payable(session: Session, payable: Payable, birth: Action, correlation_id: str) -> bool:
    """Insert a payable and its birth action; the same installment stored again is a no-op.

    Idempotent on (nfe_id, installment_number), so reprocessing never duplicates; a stored
    installment that differs from this one is a real conflict and raises.
    """
    values = {c.key: getattr(_to_row(payable), c.key) for c in PayableRow.__table__.columns}
    stmt = (
        insert(PayableRow)
        .values(**values)
        .on_conflict_do_nothing(index_elements=[PayableRow.nfe_id, PayableRow.installment_number])
    )
    if session.execute(stmt).rowcount == 1:  # type: ignore[attr-defined]  # CursorResult
        record_action(session, birth, correlation_id=correlation_id)
        return True
    stored = session.scalars(
        select(PayableRow).where(
            PayableRow.nfe_id == payable.nfe_id,
            PayableRow.installment_number == payable.installment.number,
        )
    ).one()
    same = (stored.id, stored.supplier_cnpj, stored.order_id, stored.due_date, stored.amount) == (
        payable.id,
        payable.supplier_cnpj,
        payable.order_id,
        payable.installment.due_date,
        payable.installment.amount,
    )
    if not same:
        raise ConflictingPayableError(
            f"payable {stored.id}: installment {payable.installment.number} of NF-e "
            f"{payable.nfe_id} already stored with different data"
        )
    return False


def save_payables(engine: Engine, births: Sequence[tuple[Payable, Action]]) -> int:
    """Insert the payables of one NF-e and their birth actions in one transaction; returns new."""
    with Session(engine) as session, session.begin():
        return sum(insert_payable(session, p, a, p.nfe_id) for p, a in births)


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
    with Session(engine) as session, session.begin():
        apply_payable_transition(session, source, transition, transition.entity.nfe_id)


def apply_payable_transition(
    session: Session, source: Payable, transition: Transition[Payable], correlation_id: str
) -> None:
    """State-guarded payable write plus its action, inside the caller's transaction."""
    p = transition.entity
    stmt = (
        update(PayableRow)
        .where(PayableRow.id == p.id, PayableRow.state == source.state.value)
        .values(state=p.state.value, boleto_id=p.boleto_id, corrected_by=sorted(p.corrected_by))
    )
    if session.execute(stmt).rowcount != 1:  # type: ignore[attr-defined]  # CursorResult
        raise StalePayableError(f"payable {p.id}: not in state {source.state}")
    record_action(session, transition.action, correlation_id=correlation_id)


def payables_of_order(engine: Engine, order_id: str) -> list[Payable]:
    with Session(engine) as session:
        rows = session.scalars(select(PayableRow).where(PayableRow.order_id == order_id))
        return [_to_domain(r) for r in rows]


def taken_boleto_ids(engine: Engine) -> set[str]:
    """Boletos already matched to a payable (I6)."""
    with Session(engine) as session:
        stmt = select(PayableRow.boleto_id).where(PayableRow.boleto_id.is_not(None))
        return {b for b in session.scalars(stmt) if b is not None}


def list_payables(engine: Engine, state: PayableState | None = None) -> list[Payable]:
    """The payables schedule, by due date; optionally only one state."""
    stmt = select(PayableRow).order_by(PayableRow.due_date, PayableRow.id)
    if state is not None:
        stmt = stmt.where(PayableRow.state == state.value)
    with Session(engine) as session:
        return [_to_domain(r) for r in session.scalars(stmt)]
