"""The state the container boots with: processed, without an API key, each document once."""

import re
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from application.test_reconcile_nfe import DEMO
from fastapi.testclient import TestClient

from helix.adapters.api.app import create_app
from helix.adapters.api.reasons import UNKNOWN_REASON
from helix.adapters.db.engine import make_engine
from helix.demo.batch import build, inbox
from helix.domain.document import DocumentKind

_ENGLISH = re.compile(
    r"(differs?|missing|invalid|not found|already|before|due|payable|sum of|installments?|"
    r"digitable|check the|answer|unavailable|issued|expected|found|malformed)"
)


def test_inbox_has_each_document_once() -> None:
    files = inbox(DEMO)
    numbers = [(kind, path.stem.rsplit("_", 1)[1]) for path, kind in files]
    assert len(numbers) == len(set(numbers)) == 343
    assert {p.parent.name for p, _ in files} == {"nfe", "boleto", "escaneado"}


def test_batch_is_processed_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("HELIX_LLM_MODE", raising=False)
    monkeypatch.setenv("HELIX_APPROVAL_LIMIT", "1000.00")
    files = inbox(DEMO)
    danfe = next(f for f in files if f[0].name.startswith("danfe_escaneado"))
    clean = next(f for f in files if f[0].name == "nfe_0004.xml")
    boleto = (DEMO / "boleto" / "boleto_0000.pdf", DocumentKind.BOLETO)
    counts = build(tmp_path / "state", DEMO, [clean, danfe, boleto])
    assert counts == {
        "documents": {"reconciled": 2, "exception": 1},
        "payables": {"approved": 1},
    }
    alone = tmp_path / "alone.db"  # the .db file holds everything, without its WAL
    shutil.copy(tmp_path / "state" / "helix.db", alone)
    with closing(sqlite3.connect(alone)) as db:
        assert db.execute("SELECT count(*) FROM documents").fetchone() == (3,)
    with pytest.raises(FileExistsError):
        build(tmp_path / "state", DEMO, [])


def test_queue_of_the_whole_batch_has_no_english_rule_detail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("HELIX_LLM_MODE", raising=False)
    monkeypatch.setenv("HELIX_APPROVAL_LIMIT", "1000.00")
    counts = build(tmp_path / "state", DEMO, inbox(DEMO))
    engine = make_engine(f"sqlite:///{tmp_path / 'state' / 'helix.db'}")
    try:
        client = TestClient(create_app(engine, tmp_path / "state" / "storage"))
        queue = client.get("/api/v1/exceptions").json()
        summary = client.get("/api/v1/summary").json()
    finally:
        engine.dispose()
    assert len(queue) == counts["documents"]["exception"] > 0
    findings = [f for doc in queue for f in doc["findings"]]
    english = [f["reason"] for f in findings if _ENGLISH.search(f["reason"])]
    assert english == []
    assert all(f["motive"] != UNKNOWN_REASON for f in findings)
    assert summary["documents_total"] == sum(counts["documents"].values())
    assert summary["exceptions_open"] == counts["documents"]["exception"]
    assert summary["documents_reconciled_direct"] == counts["documents"]["reconciled"]
