"""UI flow with AppTest against the API in process (TestClient): the UI only calls HTTP."""

import re
from pathlib import Path

from api.test_correction import REAL_REF, _nfe_in_exception, _work
from application.test_reconcile_nfe import DEMO
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from streamlit.testing.v1 import AppTest

from helix.adapters.ui.reasons import REASONS, business_reason

_ROOT = Path(__file__).resolve().parents[2]
_APP = str(_ROOT / "src/helix/adapters/ui/app.py")


def _app(client: TestClient, user: str = "Ana Analista", page: str = "Fila de exceções") -> AppTest:
    at = AppTest.from_file(_APP, default_timeout=30)
    at.session_state["http"] = client
    at.run()
    at.sidebar.selectbox[0].select(user)
    at.sidebar.radio[0].set_value(page)
    return at.run()


def _text(at: AppTest) -> str:
    return " ".join(e.value for e in [*at.markdown, *at.caption, *at.subheader, *at.info])


def test_every_rule_code_in_src_has_business_text() -> None:
    used: set[str] = set()
    for path in (_ROOT / "src/helix").rglob("*.py"):
        used |= set(re.findall(r'[Ff]inding\(\s*"([RC]\d\d)"', path.read_text(encoding="utf-8")))
    used |= set(
        re.findall(
            r"^\| ([RC]\d\d) \|",
            (_ROOT / "docs/adr/0009-regras-e-confianca.md").read_text(encoding="utf-8"),
            re.M,
        )
    )
    used |= {"EXTRACTION_FAILED", "PROCESSING_FAILED"}
    assert used <= set(REASONS), used - set(REASONS)
    assert all(not re.search(r"\b[RC]\d\d\b", text) for text in REASONS.values())
    assert business_reason("ZZ99") != ""


def test_exception_shows_business_reason_and_correction_clears_it(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    doc_id = _nfe_in_exception(client, engine, tmp_path)
    at = _app(client)
    shown = _text(at)
    assert REASONS["C01"] in shown
    assert "C01" not in " ".join(e.value for e in at.markdown)
    at.text_input(key=f"name-{doc_id}").set_value("order_reference")
    at.text_input(key=f"value-{doc_id}").set_value(REAL_REF)
    at.button(key=f"correct-{doc_id}").click()
    at.run()
    assert not at.exception
    assert client.get(f"/api/v1/documents/{doc_id}").json()["state"] == "extracted"
    assert "Nenhuma exceção pendente" in _text(at)


def test_reject_from_the_queue(client: TestClient, engine: Engine, tmp_path: Path) -> None:
    doc_id = _nfe_in_exception(client, engine, tmp_path)
    at = _app(client)
    at.button(key=f"reject-{doc_id}").click().run()
    assert at.error  # the API refuses a rejection without reason (I10); the UI shows it
    at.text_input(key=f"why-{doc_id}").set_value("fornecedor errado")
    at.button(key=f"reject-{doc_id}").click().run()
    assert client.get(f"/api/v1/documents/{doc_id}").json()["state"] == "rejected"


def test_xml_direto_flow_reaches_the_schedule_and_approvals(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    nfe = (DEMO / "nfe" / "nfe_0004.xml").read_bytes()
    boleto = (DEMO / "boleto" / "boleto_0000.pdf").read_bytes()
    client.post("/api/v1/documents", files={"file": ("n.xml", nfe)}, data={"kind": "nfe"})
    client.post("/api/v1/documents", files={"file": ("b.pdf", boleto)}, data={"kind": "boleto"})
    states = [_work(engine, tmp_path) for _ in range(6)]
    assert "reconciled" in states
    at = _app(client, page="Agenda de pagamentos")
    rows = at.table[0].value.to_dict("records")
    assert len(rows) == 1 and rows[0]["Situação"] in {"Pronto", "Aprovado"}
    assert not at.exception
