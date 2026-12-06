"""Use case: deliver an approved payable to the (simulated) ERP."""

from datetime import datetime

from sqlalchemy import Engine

from helix.adapters.db.payables import commit_payable_transition, load_payable
from helix.domain.payable import Payable


def export_payable(engine: Engine, payable_id: str, at: datetime) -> Payable:
    source = load_payable(engine, payable_id)
    if source is None:
        raise LookupError(f"payable {payable_id} not found")
    transition = source.export(at)
    commit_payable_transition(engine, source, transition)
    return transition.entity
