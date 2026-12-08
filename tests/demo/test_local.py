"""The one-command local demo: own database, loopback only, and it never takes a busy port."""

import os
import socket
from pathlib import Path

import pytest

from helix.demo import __main__ as local


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, int, str, int]]:
    calls: list[tuple[Path, int, str, int]] = []

    def serve(state: Path, port: int, host: str, api_port: int) -> int:
        assert (state / "helix.db").is_file()
        calls.append((state, port, host, api_port))
        return 0

    monkeypatch.setattr(local, "serve", serve)
    monkeypatch.setattr(local, "inbox", lambda demo: [])
    return calls


def _free_ports() -> tuple[int, int]:
    with socket.create_server(("127.0.0.1", 0)) as a, socket.create_server(("127.0.0.1", 0)) as b:
        return a.getsockname()[1], b.getsockname()[1]


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> str | int | None:
    monkeypatch.setattr("sys.argv", ["helix.demo", *argv])
    with pytest.raises(SystemExit) as exit_info:
        local.main()
    return exit_info.value.code


def test_demo_ignores_the_callers_database_and_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, served: list[tuple[Path, int, str, int]]
) -> None:
    mine = tmp_path / "mine.db"
    mine.write_bytes(b"mine")
    for name, value in {
        "HELIX_DATABASE_URL": f"sqlite:///{mine}",
        "GEMINI_API_KEY": "not-a-key",
        "HELIX_LLM_MODE": "live",
        "HELIX_LLM_MODEL": "other",
        "HELIX_LLM_RECORDINGS_DIR": str(tmp_path),
        "HELIX_APPROVAL_LIMIT": "1",
    }.items():
        monkeypatch.setenv(name, value)
    ui, api = _free_ports()
    assert _run(monkeypatch, "--port", str(ui), "--api-port", str(api)) == 0
    [(state, port, host, api_port)] = served
    assert (port, host, api_port) == (ui, "127.0.0.1", api)
    assert mine.read_bytes() == b"mine"
    assert not state.exists()
    assert "GEMINI_API_KEY" not in os.environ and os.environ["HELIX_LLM_MODE"] == "offline"
    assert os.environ["HELIX_APPROVAL_LIMIT"] == "150.00"


@pytest.mark.parametrize("busy", ["--port", "--api-port"])
def test_busy_port_is_refused_before_anything_starts(
    monkeypatch: pytest.MonkeyPatch, served: list[tuple[Path, int, str, int]], busy: str
) -> None:
    ui, api = _free_ports()
    with socket.create_server(("127.0.0.1", 0)) as other:
        taken = other.getsockname()[1]
        ports = {"--port": ui, "--api-port": api, busy: taken}
        code = _run(monkeypatch, *(str(v) for pair in ports.items() for v in pair))
        assert code == f"A porta {taken} já está em uso. Escolha outra com {busy}."
        socket.create_connection(("127.0.0.1", taken), timeout=5).close()  # still serving
    assert served == []
