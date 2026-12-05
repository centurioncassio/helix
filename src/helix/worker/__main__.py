"""`python -m helix.worker`: run the worker process until SIGINT/SIGTERM."""

import argparse
import logging
import os
import signal
import threading
import uuid
from types import FrameType

from helix.adapters.db.engine import make_engine
from helix.adapters.extraction.readers import default_readers
from helix.application.approval import approval_limit
from helix.application.process_document import Processor
from helix.application.worker import RetryPolicy
from helix.logging import configure_logging, log_event
from helix.settings import storage_dir
from helix.worker import run_loop

logger = logging.getLogger("helix.worker")


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.worker", description=__doc__)
    parser.add_argument(
        "--interval",
        type=float,
        default=float(os.environ.get("HELIX_WORKER_INTERVAL") or 2.0),
        help="seconds to wait when no document is due (env HELIX_WORKER_INTERVAL, default 2)",
    )
    args = parser.parse_args()

    configure_logging()
    worker_id = f"worker-{uuid.uuid4().hex[:8]}"
    stop = threading.Event()

    def request_stop(signum: int, _frame: FrameType | None) -> None:
        log_event(
            logger, "worker_stopping", worker_id=worker_id, signal=signal.Signals(signum).name
        )
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    engine = make_engine()
    processor = Processor(engine, storage_dir(), default_readers(), approval_limit())
    log_event(logger, "worker_started", worker_id=worker_id, interval=args.interval)
    run_loop(engine, worker_id, processor.step(), RetryPolicy(), args.interval, stop)
    engine.dispose()
    log_event(logger, "worker_stopped", worker_id=worker_id)


if __name__ == "__main__":
    main()
