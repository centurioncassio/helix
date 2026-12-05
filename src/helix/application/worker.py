"""Worker: claim a document, run its next step, persist the result (ADR-0004, I12)."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Engine

from helix.adapters.db.queue import StepResult, claim, commit_step
from helix.domain.document import Document, DocumentState
from helix.logging import log_event

logger = logging.getLogger("helix.worker")

Step = Callable[[Document, datetime], StepResult]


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
        result = step(doc, now)
    except Exception as exc:  # any step failure counts as an attempt (I12), never a silent loop
        reason = f"{type(exc).__name__}: {exc}"
        fail = (
            doc.processing_failed if doc.state is DocumentState.EXTRACTED else doc.extraction_failed
        )
        failed = fail(policy.max_attempts, reason, now)
        result = StepResult(failed.entity, (failed.action,))
        if failed.entity.state is doc.state:
            retry_at = now + policy.delay(failed.entity.attempts)
    commit_step(engine, worker_id, doc, result, retry_at)
    log_event(
        logger,
        "document_step",
        doc.id,
        worker_id=worker_id,
        from_state=doc.state.value,
        to_state=result.document.state.value,
        attempts=result.document.attempts,
        payables=len(result.births) + len(result.payable_moves),
    )
    return result.document
