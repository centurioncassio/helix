"""The one-command local demo: own database, loopback only, and it never takes a busy port."""

import os
import socket
from pathlib import Path

import pytest

from helix.demo import __main__ as local


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, int, str]]:
    calls: list[tuple[Path, int, str]] = []

    def serve(state: Path, port: int, host: str) -> int:
        assert (state / "helix.db").is_file()
        calls.append((state, port, host))
        return 0

    monkeypatch.setattr(local, "serve", serve)
    monkeypatch.setattr(local, "inbox", lambda demo: [])
    monkeypatch.setattr(local, "ensure_web", lambda: Path("web-dist"))
    return calls


def _free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as server:
        return int(server.getsockname()[1])


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> str | int | None:
    monkeypatch.setattr("sys.argv", ["helix.demo", *argv])
    with pytest.raises(SystemExit) as exit_info:
        local.main()
    return exit_info.value.code


def test_demo_ignores_the_callers_database_and_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, served: list[tuple[Path, int, str]]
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
    port_free = _free_port()
    assert _run(monkeypatch, "--port", str(port_free)) == 0
    [(state, port, host)] = served
    assert (port, host) == (port_free, "127.0.0.1")
    assert os.environ["HELIX_WEB_DIR"] == "web-dist"
    assert mine.read_bytes() == b"mine"
    assert not state.exists()
    assert "GEMINI_API_KEY" not in os.environ and os.environ["HELIX_LLM_MODE"] == "offline"
    assert os.environ["HELIX_APPROVAL_LIMIT"] == "150.00"


def test_busy_port_is_refused_before_anything_starts(
    monkeypatch: pytest.MonkeyPatch, served: list[tuple[Path, int, str]]
) -> None:
    with socket.create_server(("127.0.0.1", 0)) as other:
        taken = other.getsockname()[1]
        code = _run(monkeypatch, "--port", str(taken))
        assert code == f"A porta {taken} já está em uso. Escolha outra com --port."
        socket.create_connection(("127.0.0.1", taken), timeout=5).close()  # still serving
    assert served == []


def test_without_the_built_interface_or_node_it_says_how_to_run_without_node(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(local, "WEB", tmp_path)
    monkeypatch.setattr("shutil.which", lambda name: None)
    with pytest.raises(SystemExit) as exit_info:
        local.ensure_web()
    assert "docker build" in str(exit_info.value.code)


def test_the_built_interface_is_used_as_is(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<div id='root'></div>")
    monkeypatch.setattr(local, "WEB", tmp_path)
    assert local.ensure_web() == tmp_path / "dist"
