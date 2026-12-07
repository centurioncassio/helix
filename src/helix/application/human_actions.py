"""Use cases: human decisions on payables (I8, I9) and documents in exception."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Engine

from helix.adapters.db.documents import (
    commit_correction,
    commit_document_transition,
    load_document,
)
from helix.adapters.db.extractions import latest_extraction
from helix.adapters.db.payables import commit_payable_transition, load_payable
from helix.domain.audit import User
from helix.domain.document import Document
from helix.domain.extraction import (
    human_extraction,
    require_confirmed_installments,
    typed_fields,
)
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


def correct_document(
    engine: Engine, document_id: str, user: User, patch: dict[str, Any], at: datetime
) -> Document:
    """EXCEPTION -> EXTRACTED with a new human extraction; the worker reruns the rules (ADR-0015).

    The patch overrides top-level fields of the latest extraction; before/after go to the trail.
    Without an extraction (the reading was refused) the patch must bring every required field.
    """
    source = load_document(engine, document_id)
    if source is None:
        raise LookupError(f"document {document_id} not found")
    latest = latest_extraction(engine, document_id)
    require_confirmed_installments(latest, patch)
    before = {} if latest is None else dict(latest.fields)
    after = {**before, **typed_fields(patch)}
    transition = source.correct(user, before, after, at)
    version = 1 if latest is None else latest.version + 1
    extraction = human_extraction(
        document_id, version, after, user.id, source.kind, source.format, at
    )
    commit_correction(engine, source, transition, extraction)
    return transition.entity
