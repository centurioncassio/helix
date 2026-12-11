"""The demo container never looks healthy with a dead process, and never keeps visitor state."""

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from helix.demo.supervisor import api_command, reset_state, supervise, worker_commands

_SLEEP = (sys.executable, "-c", "import time; time.sleep(60)")
_DIE = (sys.executable, "-c", "pass")  # even a clean exit is a death here


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[bytes]]:
    processes: list[subprocess.Popen[bytes]] = []
    real = subprocess.Popen

    def popen(command: tuple[str, ...]) -> subprocess.Popen[bytes]:
        processes.append(real(command))
        return processes[-1]

    monkeypatch.setattr("helix.demo.supervisor.subprocess.Popen", popen)
    return processes


@pytest.mark.parametrize("dead", ["api", "worker"])
def test_any_dead_process_stops_the_others_and_fails(
    started: list[subprocess.Popen[bytes]], dead: str
) -> None:
    commands = {n: _DIE if n == dead else _SLEEP for n in ("api", "worker")}
    api = commands.pop("api")
    assert supervise(api, commands, lambda: True, threading.Event()) == 1
    assert started and all(p.poll() is not None for p in started)


def test_nothing_public_starts_before_the_api_answers(
    started: list[subprocess.Popen[bytes]],
) -> None:
    stop = threading.Event()
    threading.Timer(1.0, stop.set).start()
    assert supervise(_SLEEP, {"worker": _SLEEP}, lambda: False, stop) == 0
    assert len(started) == 1 and started[0].poll() is not None


@pytest.mark.skipif(sys.platform == "win32", reason="no SIGTERM handler on Windows")
def test_a_process_that_ignores_sigterm_is_killed(started: list[subprocess.Popen[bytes]]) -> None:
    code = "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"
    stop = threading.Event()
    threading.Timer(1.0, stop.set).start()
    begin = time.monotonic()
    assert supervise((sys.executable, "-c", code), {}, lambda: False, stop, grace=0.5) == 0
    assert started[0].returncode == -9  # SIGKILL
    assert time.monotonic() - begin < 10


def test_boot_drops_what_the_last_visitor_changed(tmp_path: Path) -> None:
    source, target = tmp_path / "batch", tmp_path / "run"
    (source / "storage").mkdir(parents=True)
    (source / "helix.db").write_text("processed")
    for _ in range(2):
        reset_state(source, target)
        assert (target / "helix.db").read_text() == "processed"
        assert os.listdir(target / "storage") == []
        (target / "helix.db").write_text("changed")
        (target / "storage" / "visitor").write_text("x")


def test_the_api_is_the_only_public_process_and_the_worker_has_no_port() -> None:
    public = list(api_command(1234))
    assert public[public.index("--host") + 1] == "0.0.0.0"  # noqa: S104  # public on purpose
    assert public[public.index("--port") + 1] == "1234"
    local = list(api_command(1234, "127.0.0.1"))
    assert local[local.index("--host") + 1] == "127.0.0.1"
    assert list(worker_commands()) == ["worker"]
    assert not {"--host", "--port"} & set(worker_commands()["worker"])
