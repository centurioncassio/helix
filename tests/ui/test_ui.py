"""UI flow with AppTest against the API in process (TestClient): the UI only calls HTTP."""

import json
import re
from pathlib import Path

import pytest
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
    used |= {"EXTRACTION_FAILED", "PROCESSING_FAILED", "CONFIRMATION_REQUIRED"}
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


@pytest.mark.parametrize("n", ["0006", "0030"])  # read right / two due dates misread by the AI
def test_scanned_danfe_is_confirmed_or_corrected_on_the_screen(
    client: TestClient, engine: Engine, tmp_path: Path, n: str
) -> None:
    """#88: prefilled fields -> confirm (unchanged or fixed) -> reconciled with the right dates."""
    pdf = (DEMO / "escaneado" / f"danfe_escaneado_{n}.pdf").read_bytes()
    r = client.post("/api/v1/documents", files={"file": ("d.pdf", pdf)}, data={"kind": "nfe"})
    doc_id = r.json()["document_id"]
    assert client.get(f"/api/v1/documents/{doc_id}").json()["extracted_fields"] is None
    assert _work(engine, tmp_path) == "exception"
    read = client.get("/api/v1/exceptions").json()[0]["extracted_fields"]
    truth = json.loads((DEMO / "gabarito" / f"nfe_{n}.json").read_text("utf-8"))["expected_fields"]
    assert read["issued_at"] == truth["issued_at"][:10]
    assert read["total"] == truth["total"]

    at = _app(client)
    assert REASONS["CONFIRMATION_REQUIRED"] in _text(at)
    assert at.text_input(key=f"field-access_key-{doc_id}").value == truth["access_key"]
    assert at.text_input(key=f"field-issued_at-{doc_id}").value == truth["issued_at"][:10]
    fixed = 0
    for i, right in enumerate(truth["duplicatas"]):
        assert at.text_input(key=f"dup-{i}-amount-{doc_id}").value == right["amount"]
        due = at.text_input(key=f"dup-{i}-due_date-{doc_id}")
        if due.value != right["due_date"]:
            due.set_value(right["due_date"])
            fixed += 1
    assert fixed == (2 if n == "0030" else 0)
    at.button(key=f"confirm-{doc_id}").click().run()
    assert not at.exception and not at.error
    assert _work(engine, tmp_path) == "reconciled"
    payables = client.get("/api/v1/payables").json()
    assert sorted((p["installment_number"], p["due_date"], p["amount"]) for p in payables) == [
        (d["number"], d["due_date"], d["amount"]) for d in truth["duplicatas"]
    ]


def test_detail_quoting_the_document_is_shown_as_plain_text(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    data = (DEMO / "nfe" / "nfe_0004.xml").read_bytes()
    bad = data.replace(f"<xPed>{REAL_REF}</xPed>".encode(), b"<xPed>[a](http://x)</xPed>")
    client.post("/api/v1/documents", files={"file": ("n.xml", bad)}, data={"kind": "nfe"})
    assert _work(engine, tmp_path) == "exception"
    at = _app(client)
    assert "[a](http://x)" in " ".join(t.value for t in at.text)
    assert "[a](http://x)" not in _text(at)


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


def test_wrong_installment_amount_is_r06_and_the_form_stays_until_the_nfe_reconciles(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    pdf = (DEMO / "escaneado" / "danfe_escaneado_0006.pdf").read_bytes()
    doc_id = client.post(
        "/api/v1/documents", files={"file": ("d.pdf", pdf)}, data={"kind": "nfe"}
    ).json()["document_id"]
    assert _work(engine, tmp_path) == "exception"
    truth = json.loads((DEMO / "gabarito" / "nfe_0006.json").read_text("utf-8"))["expected_fields"]
    right = truth["duplicatas"][0]["amount"]

    at = _app(client)
    at.text_input(key=f"dup-0-amount-{doc_id}").set_value("1.00")
    at.button(key=f"confirm-{doc_id}").click().run()
    assert not at.exception and not at.error
    assert _work(engine, tmp_path) == "exception"
    doc = client.get(f"/api/v1/documents/{doc_id}").json()
    assert "R06" in [f["code"] for f in doc["findings"]]

    at = _app(client)
    assert at.text_input(key=f"dup-0-amount-{doc_id}").value == "1.00"
    at.text_input(key=f"dup-0-amount-{doc_id}").set_value(right)
    at.button(key=f"confirm-{doc_id}").click().run()
    assert not at.exception and not at.error
    assert _work(engine, tmp_path) == "reconciled"


def test_exception_title_and_api_error_are_shown_as_plain_text(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    data = (DEMO / "nfe" / "nfe_0004.xml").read_bytes()
    bad = data.replace(f"<xPed>{REAL_REF}</xPed>".encode(), b"<xPed>fffffffffffffff</xPed>")
    name = "x.xml"
    client.post("/api/v1/documents", files={"file": (name, bad)}, data={"kind": "nfe"})
    assert _work(engine, tmp_path) == "exception"
    at = _app(client)
    assert chr(92) + "(nfe" in at.subheader[0].value
    doc_id = client.get("/api/v1/exceptions").json()[0]["id"]
    at.text_input(key=f"name-{doc_id}").set_value("total")
    at.text_input(key=f"value-{doc_id}").set_value("**[b](http://y)**")
    at.button(key=f"correct-{doc_id}").click().run()
    assert at.error
    assert "[b](http://y)" not in at.error[0].value


def _send(at: AppTest, name: str, content: bytes) -> AppTest:
    at.file_uploader[0].set_value((name, content, "application/octet-stream")).run()
    return next(b for b in at.button if b.label == "Enviar").click().run()


def test_uploads_stop_at_the_session_limit(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T13: the third file never reaches the API; a refused file counts."""
    monkeypatch.setenv("HELIX_UI_MAX_UPLOADS_PER_SESSION", "2")
    calls: list[str] = []
    request = client.request

    def spy(method: str, url: str, **kwargs: object) -> object:
        calls.append(f"{method} {url}")
        return request(method, url, **kwargs)  # type: ignore[arg-type]  # pass-through

    monkeypatch.setattr(client, "request", spy)
    at = _app(client, page="Enviar documento")
    _send(at, "nfe.xml", (DEMO / "nfe" / "nfe_0004.xml").read_bytes())
    assert at.success and not at.warning
    assert "1 de 2" in _text(at)
    _send(at, "fake.pdf", b"not a pdf")
    assert "415" in at.error[0].value
    assert "Limite de 2 envios" in at.warning[0].value
    at.run()
    assert not at.file_uploader and not at.button
    assert calls.count("POST /api/v1/documents") == 2
    assert _app(client, page="Enviar documento").file_uploader


def test_upload_limit_defaults_to_five_and_refuses_a_bad_value(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("HELIX_UI_MAX_UPLOADS_PER_SESSION", raising=False)
    assert "5 de 5" in _text(_app(client, page="Enviar documento"))
    monkeypatch.setenv("HELIX_UI_MAX_UPLOADS_PER_SESSION", "-1")
    at = _app(client, page="Enviar documento")
    assert at.exception and not at.file_uploader


def test_api_client_has_an_explicit_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    seen: list[object] = []
    real = httpx.Client

    def spy(*args: object, **kwargs: object) -> httpx.Client:
        seen.append(kwargs.get("timeout"))
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx, "Client", spy)
    AppTest.from_file(_APP, default_timeout=30).run()
    assert seen == [30.0]
