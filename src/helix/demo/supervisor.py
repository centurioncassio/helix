"""`python -m helix.demo.supervisor`: PID 1 of the demo container (ADR-0014, ADR-0016).

Recreates the state from the processed batch, then starts the API, which serves the web
interface and the API on the public port, and the worker once the API answers. Both are
essential: if one ends, the other is stopped and the container exits with 1, so the platform
restarts it instead of serving a page with no worker behind it.
"""

import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import FrameType

from helix.logging import configure_logging, log_event

logger = logging.getLogger("helix.supervisor")

LOCAL_HOST = "127.0.0.1"
PUBLIC_HOST = "0.0.0.0"  # noqa: S104  # the container has to be reachable from the platform
DEFAULT_PORT = 10000  # Render's default for $PORT
GRACE_SECONDS = 8.0  # below the 10 s of `docker stop` and the 30 s of Render
POLL_SECONDS = 0.2

Command = Sequence[str]


def api_command(port: int, host: str = PUBLIC_HOST) -> Command:
    return (
        *(sys.executable, "-m", "uvicorn", "--factory"),
        "helix.adapters.api.serve:create_default_app",
        *("--host", host, "--port", str(port)),
    )


def worker_commands() -> dict[str, Command]:
    return {"worker": (sys.executable, "-m", "helix.worker")}


def listening(port: int) -> bool:
    """Whether some process accepts connections on this local port."""
    try:
        with socket.create_connection((LOCAL_HOST, port), timeout=1):
            return True
    except OSError:
        return False


def reset_state(source: Path, target: Path) -> None:
    """Every boot starts from the same processed batch; what a visitor changed is dropped."""
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)


def supervise(
    api: Command,
    dependents: Mapping[str, Command],
    ready: Callable[[], bool],
    stop: threading.Event,
    grace: float = GRACE_SECONDS,
) -> int:
    """Run until `stop` (returns 0) or until any process ends by itself (returns 1)."""
    running: dict[str, subprocess.Popen[bytes]] = {}

    def start(name: str, command: Command) -> None:
        running[name] = subprocess.Popen(command)  # noqa: S603  # fixed commands, no shell
        log_event(logger, "process_started", process=name, pid=running[name].pid)

    try:
        start("api", api)
        waiting = True
        while not stop.is_set():
            for name, process in running.items():
                if process.poll() is not None:
                    log_event(logger, "process_died", process=name, code=process.returncode)
                    return 1
            if waiting and ready():
                waiting = False
                for name, command in dependents.items():
                    start(name, command)
            stop.wait(POLL_SECONDS)
        return 0
    finally:
        _terminate(running, grace)


def _terminate(running: Mapping[str, subprocess.Popen[bytes]], grace: float) -> None:
    for process in running.values():
        if process.poll() is None:
            process.terminate()
    deadline = time.monotonic() + grace
    for name, process in running.items():
        try:
            process.wait(max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            log_event(logger, "process_killed", process=name)


def serve(state: Path, port: int, host: str = PUBLIC_HOST) -> int:
    """Run API (with the web interface) and worker over `state` until asked to stop."""
    stop = threading.Event()

    def request_stop(signum: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    os.environ["HELIX_DATABASE_URL"] = f"sqlite:///{state / 'helix.db'}"
    os.environ["HELIX_STORAGE_DIR"] = str(state / "storage")
    code = supervise(api_command(port, host), worker_commands(), lambda: listening(port), stop)
    log_event(logger, "supervisor_stopped", code=code)
    return code


def main() -> None:
    configure_logging()
    state = Path(os.environ["HELIX_DEMO_RUNTIME_DIR"])
    reset_state(Path(os.environ["HELIX_DEMO_STATE_DIR"]), state)
    sys.exit(serve(state, int(os.environ.get("PORT") or DEFAULT_PORT)))


if __name__ == "__main__":
    main()
