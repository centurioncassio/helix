import json
import tracemalloc
from pathlib import Path
from typing import Any

import pytest

from helix.adapters.extraction.nfe_xml import MAX_XML_BYTES, NfeFields, UnsafeXmlError, read_nfe

DEMO = Path(__file__).resolve().parents[2] / "data" / "demo"
TRUTHS = sorted((DEMO / "gabarito").glob("nfe_*.json"))


def _as_truth(fields: NfeFields) -> dict[str, Any]:
    return {
        "issuer_cnpj": fields.issuer_cnpj,
        "recipient_cnpj": fields.recipient_cnpj,
        "number": fields.number,
        "series": fields.series,
        "access_key": fields.access_key,
        "issued_at": f"{fields.issued_at:%Y-%m-%dT%H:%M:%S}",
        "total": f"{fields.total:.2f}",
        "order_reference": fields.order_reference,
        "duplicatas": [
            {"number": d.number, "due_date": d.due_date, "amount": f"{d.amount:.2f}"}
            for d in fields.duplicatas
        ],
    }


def test_demo_batch_is_present() -> None:
    assert len(TRUTHS) >= 100


@pytest.mark.parametrize("truth_path", TRUTHS, ids=lambda p: p.stem)
def test_fields_match_ground_truth(truth_path: Path) -> None:
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    fields = read_nfe((DEMO / truth["file"]).read_bytes())
    assert _as_truth(fields) == truth["expected_fields"]


def test_reads_nfe_wrapped_in_nfeproc() -> None:
    raw = (DEMO / "nfe" / "nfe_0000.xml").read_bytes().decode("utf-8")
    body = raw.split("?>", 1)[1]
    wrapped = f'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">{body}</nfeProc>'
    assert read_nfe(wrapped.encode()).number == "1"


def test_xxe_is_refused_without_reading_the_file(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET-MARKER", encoding="utf-8")
    payload = (
        f'<?xml version="1.0"?><!DOCTYPE NFe [<!ENTITY xxe SYSTEM "{secret.as_uri()}">]>'
        '<NFe xmlns="http://www.portalfiscal.inf.br/nfe"><x>&xxe;</x></NFe>'
    ).encode()
    with pytest.raises(UnsafeXmlError) as exc:
        read_nfe(payload)
    assert "TOP-SECRET-MARKER" not in str(exc.value)


def test_billion_laughs_is_refused_without_blowing_memory() -> None:
    entities = ['<!ENTITY lol0 "lol">'] + [
        f'<!ENTITY lol{i} "{f"&lol{i - 1};" * 10}">' for i in range(1, 10)
    ]
    payload = (
        f'<?xml version="1.0"?><!DOCTYPE NFe [{"".join(entities)}]>'
        '<NFe xmlns="http://www.portalfiscal.inf.br/nfe"><x>&lol9;</x></NFe>'
    ).encode()
    tracemalloc.start()
    try:
        with pytest.raises(UnsafeXmlError):
            read_nfe(payload)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 5_000_000


def test_oversized_xml_is_refused_before_parsing() -> None:
    with pytest.raises(UnsafeXmlError, match="larger"):
        read_nfe(b" " * (MAX_XML_BYTES + 1))


@pytest.mark.parametrize(
    "payload",
    [b"<NFe", b'<root xmlns="urn:x"/>'],
    ids=["malformed", "not-nfe"],
)
def test_invalid_documents_are_refused(payload: bytes) -> None:
    with pytest.raises(UnsafeXmlError):
        read_nfe(payload)
