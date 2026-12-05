"""Use case: persist the payables of a reconciled NF-e and auto-decide approval (I3, I4, I7)."""

import json
import logging
import os
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import Engine

from helix.adapters.db.payables import commit_payable_transition, load_payable, save_payables
from helix.application.reconcile_nfe import NfeOutcome
from helix.domain.audit import EntityKind
from helix.domain.errors import InvariantViolationError
from helix.domain.money import require_money
from helix.domain.payable import Payable

logger = logging.getLogger("helix.approval")

LIMIT_ENV = "HELIX_APPROVAL_LIMIT"


def approval_limit() -> Decimal:
    """The authority limit L (docs/domain.md), read as an exact Decimal from the environment."""
    raw = os.environ.get(LIMIT_ENV, "").strip()
    try:
        return require_money(Decimal(raw), LIMIT_ENV)
    except (InvalidOperation, InvariantViolationError) as exc:
        raise ValueError(f"{LIMIT_ENV} must be a non-negative decimal amount") from exc


def persist_payables(engine: Engine, outcome: NfeOutcome) -> tuple[Payable, ...]:
    """Store the payables born from a reconciled NF-e (one per installment) with their actions."""
    births = [a for a in outcome.actions if a.entity is EntityKind.PAYABLE]
    if len(births) != len(outcome.payables):
        raise InvariantViolationError("every payable must carry its birth action (I11)")
    save_payables(engine, list(zip(outcome.payables, births, strict=True)))
    return outcome.payables


def auto_decide_payable(engine: Engine, payable_id: str, limit: Decimal, at: datetime) -> Payable:
    """READY payable -> APPROVED by the system if amount <= L and uncorrected, else to a human."""
    source = load_payable(engine, payable_id)
    if source is None:
        raise LookupError(f"payable {payable_id} not found")
    transition = source.auto_decide(limit, at)
    commit_payable_transition(engine, source, transition)
    logger.info(
        json.dumps(
            {
                "event": "payable_auto_decided",
                "correlation_id": source.nfe_id,
                "payable_id": payable_id,
                "from_state": source.state.value,
                "to_state": transition.entity.state.value,
            }
        )
    )
    return transition.entity
