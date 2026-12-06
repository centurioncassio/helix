import json
import re
import subprocess
import sys
from decimal import Decimal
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
    with pytest.raises(UnsafeXmlError, match="DOCTYPE") as exc:
        read_nfe(payload)
    assert "TOP-SECRET-MARKER" not in str(exc.value)


_PEAK_RSS_SCRIPT = """
import sys

def peak_rss():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t)
                for name in ("peak_ws", "ws", "a", "b", "c", "d", "pf", "peak_pf")
            ]

        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        fn = ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        fn(kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb)
        return c.peak_ws
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024

from helix.adapters.extraction.nfe_xml import UnsafeXmlError, read_nfe

payload = sys.stdin.buffer.read()
before = peak_rss()
try:
    read_nfe(payload)
except UnsafeXmlError as exc:
    print(exc)
print(peak_rss() - before)
"""


def test_billion_laughs_is_refused_without_blowing_memory() -> None:
    entities = ['<!ENTITY lol0 "lol">'] + [
        f'<!ENTITY lol{i} "{f"&lol{i - 1};" * 10}">' for i in range(1, 10)
    ]
    payload = (
        f'<?xml version="1.0"?><!DOCTYPE NFe [{"".join(entities)}]>'
        '<NFe xmlns="http://www.portalfiscal.inf.br/nfe"><x>&lol9;</x></NFe>'
    ).encode()
    done = subprocess.run(  # noqa: S603 - fixed interpreter and constant script, payload via stdin
        [sys.executable, "-c", _PEAK_RSS_SCRIPT],
        input=payload,
        capture_output=True,
        check=True,
        timeout=60,
    )
    reason, growth = done.stdout.decode().strip().splitlines()
    assert "amplification" in reason
    assert int(growth) < 20_000_000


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


_ICMS_SN = re.compile(r"<ICMSSN102>.*?</ICMSSN102>", re.DOTALL)


def _demo_xml() -> str:
    return (DEMO / "nfe" / "nfe_0000.xml").read_bytes().decode("utf-8")


def _deson_xml(indicator: str) -> bytes:
    icms40 = (
        "<ICMS40><orig>0</orig><CST>40</CST><vICMSDeson>10.00</vICMSDeson>"
        f"<motDesICMS>9</motDesICMS>{indicator}</ICMS40>"
    )
    raw = _demo_xml()
    assert _ICMS_SN.search(raw)
    return _ICMS_SN.sub(icms40, raw).encode()


def test_deson_is_deducted_only_when_indicator_is_one() -> None:
    assert read_nfe(_deson_xml("<indDeduzDeson>1</indDeduzDeson>")).items_total == Decimal("252.11")
    assert read_nfe(_deson_xml("")).items_total == Decimal("262.11")


def test_service_item_value_is_counted_once() -> None:
    raw = _demo_xml()
    det = raw[raw.index("<det ") : raw.index("</det>") + 6]
    service = (
        '<det nItem="2"><prod><cProd>S1</cProd><cEAN>SEM GTIN</cEAN><xProd>SERVICO</xProd>'
        "<NCM>00</NCM><CFOP>5933</CFOP><uCom>UN</uCom><qCom>1.0000</qCom><vUnCom>100.00</vUnCom>"
        "<vProd>100.00</vProd><cEANTrib>SEM GTIN</cEANTrib><uTrib>UN</uTrib><qTrib>1.0000</qTrib>"
        "<vUnTrib>100.00</vUnTrib><indTot>1</indTot></prod><imposto><ISSQN><vBC>100.00</vBC>"
        "<vAliq>5.00</vAliq><vISSQN>5.00</vISSQN><cMunFG>0000000</cMunFG><cListServ>01.01</cListServ>"
        "<indISS>1</indISS><indIncentivo>2</indIncentivo></ISSQN></imposto></det>"
    )
    raw = raw.replace(det, det + service).replace(
        "</ICMSTot>", "</ICMSTot><ISSQNtot><vServ>100.00</vServ></ISSQNtot>"
    )
    assert read_nfe(raw.encode()).items_total == Decimal("362.11")
