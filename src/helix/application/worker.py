"""Worker: claim a document, run its next step, persist the result (ADR-0004, I12)."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Engine
from sqlalchemy.exc import StatementError

from helix.adapters.db.queue import LeaseLostError, StepResult, claim, commit_step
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


def describe_error(exc: Exception) -> str:
    """Type and message; a database error without its SQL and parameters (document content)."""
    cause = exc.orig if isinstance(exc, StatementError) else exc
    return f"{type(exc).__name__}: {cause}"


def run_once(
    engine: Engine, worker_id: str, step: Step, now: datetime, policy: RetryPolicy
) -> Document | None:
    """Process at most one document; return its new state, or None if nothing was due.

    A failure of the step or of its commit counts as an attempt (I12). `commit_step` has rolled
    back by then, so the failure is written alone, in a new transaction under the same lease. If
    that write fails too (database locked), the error is raised and the lease expiry retries.
    """
    doc = claim(engine, worker_id, now, policy.lease)
    if doc is None:
        return None
    try:
        result = step(doc, now)
        commit_step(engine, worker_id, doc, result, None)
    except LeaseLostError:
        raise  # another worker may own the document: its attempts are not ours to count
    except Exception as exc:  # any other failure counts as an attempt (I12), never a silent loop
        log_event(
            logger,
            "document_step_failed",
            doc.id,
            worker_id=worker_id,
            from_state=doc.state.value,
            error=type(exc).__name__,
        )
        fail = (
            doc.processing_failed if doc.state is DocumentState.EXTRACTED else doc.extraction_failed
        )
        failed = fail(policy.max_attempts, describe_error(exc), now)
        result = StepResult(failed.entity, (failed.action,))
        retrying = failed.entity.state is doc.state
        retry_at = now + policy.delay(failed.entity.attempts) if retrying else None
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
