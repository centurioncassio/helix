"""UI flow with AppTest against the API in process (TestClient): the UI only calls HTTP."""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from api.test_correction import REAL_REF, _nfe_in_exception, _work
from application.test_reconcile_nfe import DEMO
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from streamlit.testing.v1 import AppTest

from helix.adapters.api.reasons import REASONS, business_reason
from helix.adapters.db.models import ActionRow, DocumentRow, ExtractionRow, PayableRow
from helix.adapters.extraction.readers import default_readers
from helix.application.verify_trail import verify_trail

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


REFUSED_DANFE = "danfe_escaneado_0010"  # the recorded AI answer fails the schema
REFUSED_BOLETO = "escaneado_boleto_0005"


def _truth(stem: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((DEMO / "gabarito" / f"{stem}.json").read_text("utf-8"))
    return loaded


def _send_file(client: TestClient, file: str, kind: str) -> str:
    content = (DEMO / file).read_bytes()
    r = client.post(
        "/api/v1/documents", files={"file": (Path(file).name, content)}, data={"kind": kind}
    )
    doc_id: str = r.json()["document_id"]
    return doc_id


def _refused(client: TestClient, engine: Engine, tmp_path: Path, stem: str) -> str:
    """A scan whose AI answer is refused: exception with no extraction at all."""
    kind = "nfe" if stem.startswith("danfe") else "boleto"
    doc_id = _send_file(client, f"escaneado/{stem}.pdf", kind)
    assert _work(engine, tmp_path) == "exception"
    assert client.get(f"/api/v1/documents/{doc_id}").json()["extracted_fields"] is None
    return doc_id


def _printed(stem: str) -> dict[str, str]:
    """What a human reads on the paper, by widget key: the form has none of it."""
    t = _truth(stem)["expected_fields"]
    if not stem.startswith("danfe"):
        names = ("digitable_line", "beneficiary_cnpj", "order_id", "due_date", "amount")
        number = t["document_number"].split("/")[1]
        return {f"field-{n}": t[n] for n in names} | {"field-installment_number": number}
    same = ("access_key", "issuer_cnpj", "recipient_cnpj", "number", "series", "total")
    typed = {f"field-{n}": t[n] for n in (*same, "order_reference")}
    typed |= {"field-issued_at": t["issued_at"][:10], "field-items_total": t["total"]}
    for i, row in enumerate(t["duplicatas"]):
        typed |= {f"dup-{i}-{n}": row[n] for n in ("number", "due_date", "amount")}
    return typed


def _open_form(at: AppTest, doc_id: str) -> AppTest:
    """Closed until asked for, except a DANFE that already has fields to confirm."""
    for toggle in at.toggle:
        if toggle.key == f"open-{doc_id}" and not toggle.value:
            assert not [t for t in at.text_input if t.key == f"field-amount-{doc_id}"]
            return toggle.set_value(True).run()
    return at


def _fill(at: AppTest, doc_id: str, typed: dict[str, str]) -> AppTest:
    _open_form(at, doc_id)
    rows = len([k for k in typed if k.startswith("dup-") and k.endswith("-number")])
    if rows > 1:
        at.number_input(key=f"count-{doc_id}").set_value(rows).run()
    for key, value in typed.items():
        at.text_input(key=f"{key}-{doc_id}").set_value(value)
    at.button(key=f"confirm-{doc_id}").click().run()
    assert not at.exception
    return at


def _nothing_recorded(engine: Engine, doc_id: str) -> None:
    with Session(engine) as s:
        assert s.get_one(DocumentRow, doc_id).state == "exception"
        assert not s.scalars(select(ExtractionRow).where(ExtractionRow.document_id == doc_id)).all()
        assert not s.scalars(select(ActionRow).where(ActionRow.kind == "correct")).all()
        assert not s.scalars(select(PayableRow).where(PayableRow.nfe_id == doc_id)).all()


def test_refused_danfe_is_filled_by_hand_fixed_and_reconciled(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    """#97: blank form -> a wrong amount is R06 -> fixed on the same form -> payables are born."""
    doc_id = _refused(client, engine, tmp_path, REFUSED_DANFE)
    at = _open_form(_app(client), doc_id)
    inputs = [t for t in at.text_input if t.key and t.key.startswith(("field-", "dup-"))]
    assert len(inputs) == 12 and all(t.value == "" for t in inputs)

    typed = _printed(REFUSED_DANFE)
    _fill(at, doc_id, typed | {"dup-0-amount": "1.00"})
    assert not at.error
    assert _work(engine, tmp_path) == "exception"
    doc = client.get(f"/api/v1/documents/{doc_id}").json()
    assert [f["code"] for f in doc["findings"]] == ["R06"]
    assert client.get("/api/v1/payables").json() == []

    at = _app(client)
    at.text_input(key=f"dup-0-amount-{doc_id}").set_value(typed["dup-0-amount"])
    at.button(key=f"confirm-{doc_id}").click().run()
    assert not at.exception and not at.error
    assert _work(engine, tmp_path) == "reconciled"

    truth = _truth(REFUSED_DANFE)["expected_fields"]["duplicatas"]
    payables = client.get("/api/v1/payables").json()
    assert sorted((p["installment_number"], p["due_date"], p["amount"]) for p in payables) == [
        (d["number"], d["due_date"], d["amount"]) for d in truth
    ]
    with Session(engine) as s:
        first = s.scalars(
            select(ActionRow).where(ActionRow.kind == "correct").order_by(ActionRow.id)
        ).first()
        assert first is not None and first.user_id == "u-analyst-1"
        assert first.before == {} and first.after["total"] == typed["field-total"]
        sources = s.execute(
            select(ExtractionRow.source, ExtractionRow.created_by, ExtractionRow.model)
        ).all()
        assert all(p.corrected_by == ["u-analyst-1"] for p in s.scalars(select(PayableRow)))
    assert [tuple(r) for r in sources] == [("human", "u-analyst-1", None)] * 2
    assert verify_trail(engine, tmp_path / "files").broken == ()


def test_refused_boleto_is_filled_by_hand_and_every_boleto_rule_still_applies(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    """#97: R01, R04 and R05 bar typed values as they bar read ones; then roles and I9 apply."""
    _send_file(client, _truth(REFUSED_BOLETO)["duplicata"]["nfe_file"], "nfe")
    assert _work(engine, tmp_path) == "reconciled"
    doc_id = _refused(client, engine, tmp_path, REFUSED_BOLETO)
    typed = _printed(REFUSED_BOLETO)
    line, cnpj = typed["field-digitable_line"], typed["field-beneficiary_cnpj"]
    wrong = [
        ("R05", {"field-amount": "1.00"}),
        ("R05", {"field-due_date": "2018-01-01"}),
        ("R04", {"field-digitable_line": line[:-1] + str((int(line[-1]) + 1) % 10)}),
        ("R01", {"field-beneficiary_cnpj": cnpj[:-1] + str((int(cnpj[-1]) + 1) % 10)}),
    ]
    for code, patch in wrong:
        at = _fill(_app(client), doc_id, typed | patch)
        assert not at.error
        assert _work(engine, tmp_path) == "exception"
        doc = client.get(f"/api/v1/documents/{doc_id}").json()
        assert [f["code"] for f in doc["findings"]] == [code], patch
    printed = {  # separators as the paper shows them
        "field-digitable_line": f"{line[:5]}.{line[5:10]} {line[10:15]}.{line[15:21]} "
        f"{line[21:26]}.{line[26:32]} {line[32]} {line[33:]}",
        "field-beneficiary_cnpj": f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}",
    }
    at = _fill(_app(client), doc_id, typed | printed)
    assert not at.error
    assert _work(engine, tmp_path) == "reconciled"
    fields = client.get(f"/api/v1/documents/{doc_id}").json()["extracted_fields"]
    assert (fields["digitable_line"], fields["beneficiary_cnpj"]) == (line, cnpj)
    payable = next(p for p in client.get("/api/v1/payables").json() if p["boleto_id"] == doc_id)
    assert payable["state"] == "awaiting_approval"  # a human touched it: never automatic (I7)
    approve = f"/api/v1/payables/{payable['id']}/approve"
    r = client.post(approve, headers={"X-Helix-User": "u-analyst-1"})
    assert r.status_code == 422 and "I9" in r.json()["detail"]


@pytest.mark.parametrize("stem", [REFUSED_DANFE, REFUSED_BOLETO])
def test_incomplete_fill_is_refused_naming_the_blank_field_and_records_nothing(
    client: TestClient, engine: Engine, tmp_path: Path, stem: str
) -> None:
    doc_id = _refused(client, engine, tmp_path, stem)
    typed = _printed(stem)
    for key in typed:
        at = _fill(_app(client), doc_id, typed | {key: "  "})
        label = at.text_input(key=f"{key}-{doc_id}").label
        error = at.error[0].value.replace(chr(92), "")
        assert "422: missing required fields" in error and label in error, key
    _nothing_recorded(engine, doc_id)


@pytest.mark.parametrize("amounts", [("19.89", "19.89"), ("1.00", "38.78")])
def test_installment_number_typed_twice_is_refused_then_fixed_on_the_same_form(
    client: TestClient, engine: Engine, tmp_path: Path, amounts: tuple[str, str]
) -> None:
    """Review of #97: equal rows lost a payable, different ones left the document stuck."""
    doc_id = _refused(client, engine, tmp_path, REFUSED_DANFE)
    printed = _printed(REFUSED_DANFE)
    typed = {k: v for k, v in printed.items() if not k.startswith("dup-2")}
    typed |= {f"dup-1-{n}": typed[f"dup-0-{n}"] for n in ("number", "due_date")}
    typed |= {f"dup-{n}-amount": amount for n, amount in enumerate(amounts)}
    at = _fill(_app(client), doc_id, typed)
    assert "número de duplicata '001' repetido" in at.error[0].value.replace(chr(92), "")
    _nothing_recorded(engine, doc_id)
    assert _work(engine, tmp_path) is None

    at.text_input(key=f"dup-1-number-{doc_id}").set_value("002")
    at.button(key=f"confirm-{doc_id}").click().run()
    assert not at.exception and not at.error
    assert _work(engine, tmp_path) == "reconciled"
    payables = client.get("/api/v1/payables").json()
    assert sorted((p["installment_number"], p["amount"]) for p in payables) == [
        ("001", amounts[0]),
        ("002", amounts[1]),
    ]


def test_fill_by_an_unknown_user_or_without_installments_is_refused_by_the_api(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    doc_id = _refused(client, engine, tmp_path, REFUSED_DANFE)
    t = _printed(REFUSED_DANFE)
    fields: dict[str, Any] = {
        k.removeprefix("field-"): v for k, v in t.items() if k.startswith("field-")
    }
    row = {n: t[f"dup-0-{n}"] for n in ("number", "due_date", "amount")}
    url = f"/api/v1/documents/{doc_id}/correct"
    ana = {"X-Helix-User": "u-analyst-1"}
    complete = {"fields": {**fields, "installments": [row]}}
    assert client.post(url, headers={"X-Helix-User": "intruder"}, json=complete).status_code == 401
    timed = {**complete["fields"], "issued_at": "2018-08-17T10:00:00-03:00"}
    for refused in (fields, {**fields, "installments": []}, timed):
        r = client.post(url, headers=ana, json={"fields": refused})
        assert r.status_code == 422 and r.json()["code"] == "invariant-violation"
    _nothing_recorded(engine, doc_id)


def test_every_refused_scan_of_the_batch_has_a_way_out_on_the_screen(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    """#97: filled as printed, the clean ones reconcile and the wrong boletos still stop at C02."""
    readers = default_readers()
    assert readers.danfe_scanned and readers.boleto_scanned
    ids: dict[str, str] = {}
    for path in sorted((DEMO / "escaneado").glob("*.pdf")):
        scan = readers.danfe_scanned if path.stem.startswith("danfe") else readers.boleto_scanned
        if scan.read(path.read_bytes(), path.stem)[0] is None:
            ids[path.stem] = _refused(client, engine, tmp_path, path.stem)
    danfes = [s for s in ids if s.startswith("danfe")]
    boletos = [s for s in ids if s not in danfes]
    assert (len(danfes), len(boletos)) == (7, 16)

    filled_nfes = {_truth(s)["danfe_of"] for s in danfes}
    for file in sorted({_truth(s)["duplicata"]["nfe_file"] for s in boletos} - filled_nfes):
        _send_file(client, file, "nfe")
    while _work(engine, tmp_path) is not None:
        pass
    tally: Counter[str] = Counter()
    for stem in (*danfes, *boletos):
        at = _fill(_app(client), ids[stem], _printed(stem))
        assert not at.error, stem
        while _work(engine, tmp_path) is not None:
            pass
        doc = client.get(f"/api/v1/documents/{ids[stem]}").json()
        injected = [e["rule"] for e in _truth(stem)["injected_errors"]]
        assert [f["code"] for f in doc["findings"]] == injected, stem
        assert doc["state"] == ("exception" if injected else "reconciled"), stem
        tally[f"{stem.split('_0')[0]}:{doc['state']}"] += 1
    print("\nrefused scans filled by hand:", dict(tally))
    assert tally == {
        "danfe_escaneado:reconciled": 7,
        "escaneado_boleto:reconciled": 9,
        "escaneado_boleto:exception": 7,
    }


def test_underscore_emphasis_in_the_file_name_is_shown_as_text(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    content = (DEMO / "escaneado" / f"{REFUSED_BOLETO}.pdf").read_bytes()
    name = "_a_ __b__.pdf"
    client.post("/api/v1/documents", files={"file": (name, content)}, data={"kind": "boleto"})
    assert _work(engine, tmp_path) == "exception"
    shown = _app(client).subheader[0].value
    assert not re.search(r"(?<!\\)_", shown)
    assert shown.replace(chr(92), "") == "_a_ __b__.pdf (boleto)"
