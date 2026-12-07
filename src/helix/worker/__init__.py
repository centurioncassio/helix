"""Worker process: loops `run_once` until asked to stop (ADR-0004)."""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Engine

from helix.application.worker import RetryPolicy, Step, describe_error, run_once
from helix.logging import log_event

logger = logging.getLogger("helix.worker")


def run_loop(
    engine: Engine,
    worker_id: str,
    step: Step,
    policy: RetryPolicy,
    interval: float,
    stop: threading.Event,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    """Process documents back to back; sleep `interval` seconds when idle or after an error.

    `stop` is checked between cycles only: a cycle in progress always commits and releases its
    lease before the loop exits.
    """
    while not stop.is_set():
        try:
            if run_once(engine, worker_id, step, clock(), policy) is not None:
                continue
        except Exception as exc:  # keep the process alive; the document is retried via its lease
            log_event(logger, "worker_cycle_failed", error=describe_error(exc))
        stop.wait(interval)
