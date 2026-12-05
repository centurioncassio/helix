"""Use cases: human decisions on payables (I8, I9) and documents in exception."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Engine

from helix.adapters.db.documents import commit_document_transition, load_document
from helix.adapters.db.payables import commit_payable_transition, load_payable
from helix.domain.audit import User
from helix.domain.document import Document
from helix.domain.payable import Payable


def approve_payable(
    engine: Engine, payable_id: str, user: User, limit: Decimal, at: datetime
) -> Payable:
    source = load_payable(engine, payable_id)
    if source is None:
        raise LookupError(f"payable {payable_id} not found")
    transition = source.approve(user, limit, at)
    commit_payable_transition(engine, source, transition)
    return transition.entity


def refuse_payable(
    engine: Engine, payable_id: str, user: User, reason: str, at: datetime
) -> Payable:
    source = load_payable(engine, payable_id)
    if source is None:
        raise LookupError(f"payable {payable_id} not found")
    transition = source.refuse(user, reason, at)
    commit_payable_transition(engine, source, transition)
    return transition.entity


def reject_document(
    engine: Engine, document_id: str, user: User, reason: str, at: datetime
) -> Document:
    source = load_document(engine, document_id)
    if source is None:
        raise LookupError(f"document {document_id} not found")
    transition = source.reject(user, reason, at)
    commit_document_transition(engine, source, transition)
    return transition.entity
