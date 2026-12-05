"""Worker: claim a document, run its next step, persist the result (ADR-0004, I12)."""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Engine

from helix.adapters.db.queue import claim, commit_transition
from helix.domain.document import Document
from helix.domain.transition import Transition

logger = logging.getLogger("helix.worker")

Step = Callable[[Document, datetime], Transition[Document]]


class StepFailedError(Exception):
    """A step failed; the worker retries it with backoff until attempts run out."""


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay: timedelta = timedelta(seconds=2)
    max_delay: timedelta = timedelta(minutes=5)
    lease: timedelta = timedelta(minutes=2)

    def delay(self, attempts: int) -> timedelta:
        """Exponential backoff after the given number of failed attempts, capped."""
        return min(self.base_delay * (1 << (attempts - 1)), self.max_delay)


def run_once(
    engine: Engine, worker_id: str, step: Step, now: datetime, policy: RetryPolicy
) -> Document | None:
    """Process at most one document; return its new state, or None if nothing was due."""
    doc = claim(engine, worker_id, now, policy.lease)
    if doc is None:
        return None
    retry_at: datetime | None = None
    try:
        transition = step(doc, now)
    except Exception as exc:  # any step failure counts as an attempt (I12), never a silent loop
        transition = doc.extraction_failed(policy.max_attempts, f"{type(exc).__name__}: {exc}", now)
        if transition.entity.state is doc.state:
            retry_at = now + policy.delay(transition.entity.attempts)
    commit_transition(engine, worker_id, doc, transition, retry_at)
    logger.info(
        json.dumps(
            {
                "event": "document_step",
                "correlation_id": doc.id,
                "worker_id": worker_id,
                "from_state": doc.state.value,
                "to_state": transition.entity.state.value,
                "attempts": transition.entity.attempts,
            }
        )
    )
    return transition.entity
