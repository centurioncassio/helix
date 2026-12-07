import hashlib
import io
import json
import random
from pathlib import Path

from fpdf import FPDF
from pypdf import PdfReader

from helix.domain.rules.check_digits import (
    is_valid_cnpj,
    is_valid_digitable_line,
    is_valid_nfe_key,
)
from helix.generator.batch import generate_batch, write_batch
from helix.generator.nfe import validate_against_xsd
from helix.generator.olist import SupplierOrder
from helix.generator.scan import scan_pdf

COUNT = 40


def _truth(files: dict[str, bytes], name: str) -> dict[str, object]:
    loaded: dict[str, object] = json.loads(files[f"gabarito/{name}.json"])
    return loaded


def _files(orders: list[SupplierOrder], seed: int = 7) -> dict[str, bytes]:
    return {f.name: f.content for f in generate_batch(orders, seed, COUNT)}


def test_every_xml_is_valid_against_the_official_xsd(supplier_orders: list[SupplierOrder]) -> None:
    xmls = [c for n, c in _files(supplier_orders).items() if n.endswith(".xml")]
    assert len(xmls) == COUNT + 2
    assert all(validate_against_xsd(c.decode()) == [] for c in xmls)


def test_xsd_validation_rejects_a_broken_document(supplier_orders: list[SupplierOrder]) -> None:
    xml = _files(supplier_orders)["nfe/nfe_0004.xml"].decode()
    assert validate_against_xsd(xml.replace("<mod>55</mod>", "<mod>99</mod>"))


def test_same_seed_same_bytes(supplier_orders: list[SupplierOrder], tmp_path: Path) -> None:
    write_batch(generate_batch(supplier_orders, 7, COUNT), tmp_path / "a")
    write_batch(generate_batch(supplier_orders, 7, COUNT), tmp_path / "b")

    def digest(root: Path) -> dict[str, str]:
        return {
            str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*"))
            if p.is_file()
        }

    assert digest(tmp_path / "a") == digest(tmp_path / "b")
    assert digest(tmp_path / "a")


def test_different_seed_changes_output(supplier_orders: list[SupplierOrder]) -> None:
    assert _files(supplier_orders, 7) != _files(supplier_orders, 8)


def test_clean_documents_are_consistent_with_their_source_order(
    supplier_orders: list[SupplierOrder],
) -> None:
    files = _files(supplier_orders)
    truth = _truth(files, "nfe_0004")
    fields = truth["expected_fields"]
    assert isinstance(fields, dict)
    assert truth["injected_errors"] == []
    assert is_valid_cnpj(fields["issuer_cnpj"])
    assert is_valid_nfe_key(fields["access_key"])
    assert fields["total"] == truth["source_order"]["expected_value"]  # type: ignore[index]
    assert sum(float(d["amount"]) for d in fields["duplicatas"]) == float(fields["total"])


def test_each_injected_error_is_present_and_recorded(supplier_orders: list[SupplierOrder]) -> None:
    files = _files(supplier_orders)

    value = _truth(files, "nfe_0000")
    assert value["injected_errors"] == [{"kind": "valor_divergente", "rule": "C01"}]
    assert value["expected_fields"]["total"] != value["source_order"]["expected_value"]  # type: ignore[index]

    cnpj = _truth(files, "nfe_0001")
    assert cnpj["injected_errors"] == [{"kind": "cnpj_invalido", "rule": "R01"}]
    assert not is_valid_cnpj(cnpj["expected_fields"]["issuer_cnpj"])  # type: ignore[index]
    assert is_valid_nfe_key(cnpj["expected_fields"]["access_key"])  # type: ignore[index]

    unknown = _truth(files, "nfe_0002")
    assert unknown["injected_errors"] == [{"kind": "pedido_inexistente", "rule": "C01"}]
    known = {o.order_id[:15] for o in supplier_orders}
    assert unknown["expected_fields"]["order_reference"] not in known  # type: ignore[index]

    date = _truth(files, "nfe_0003")
    assert date["injected_errors"] == [{"kind": "data_incoerente", "rule": "R07"}]
    assert date["expected_fields"]["issued_at"] < date["source_order"]["purchased_at"]  # type: ignore[index]


def test_duplicate_is_a_byte_identical_resend(supplier_orders: list[SupplierOrder]) -> None:
    files = _files(supplier_orders)
    truth = _truth(files, "nfe_0008_reenvio")
    assert truth["duplicate_of"] == "nfe/nfe_0008.xml"
    assert truth["injected_errors"] == [{"kind": "duplicado", "rule": "C03"}]
    assert files["nfe/nfe_0008_reenvio.xml"] == files["nfe/nfe_0008.xml"]


def test_suppliers_are_fictitious_and_valid_by_digit(supplier_orders: list[SupplierOrder]) -> None:
    truth = _truth(_files(supplier_orders), "nfe_0004")
    supplier = truth["supplier"]
    assert isinstance(supplier, dict)
    assert supplier["fictitious"] is True
    assert is_valid_cnpj(supplier["cnpj"])


def test_one_boleto_per_duplicata_of_each_clean_nfe(supplier_orders: list[SupplierOrder]) -> None:
    files = _files(supplier_orders)
    clean = [
        json.loads(c)
        for n, c in files.items()
        if n.startswith("gabarito/nfe_") and not json.loads(c)["injected_errors"]
    ]
    boletos = [json.loads(c) for n, c in files.items() if n.startswith("gabarito/boleto_")]
    assert len(boletos) == sum(len(t["expected_fields"]["duplicatas"]) for t in clean)
    assert all(f"{t['file']}" in files for t in boletos)
    assert all(files[t["file"]].startswith(b"%PDF-") for t in boletos)
    assert {e["rule"] for t in boletos for e in t["injected_errors"]} == {"C02"}


def test_every_boleto_line_validates_in_all_three_styles(
    supplier_orders: list[SupplierOrder],
) -> None:
    files = _files(supplier_orders)
    truths = [json.loads(c) for n, c in files.items() if n.startswith("gabarito/")]
    boletos = [t for t in truths if t["kind"] in {"boleto", "boleto_escaneado"}]
    assert {t["style"] for t in boletos} == {0, 1, 2}
    assert all(is_valid_digitable_line(t["expected_fields"]["digitable_line"]) for t in boletos)


def test_one_danfe_per_nfe_with_the_same_expected_fields(
    supplier_orders: list[SupplierOrder],
) -> None:
    files = _files(supplier_orders)
    danfes = [
        t
        for t in (json.loads(c) for n, c in files.items() if n.startswith("gabarito/danfe_"))
        if t["kind"] == "danfe"
    ]
    assert len(danfes) == COUNT
    for t in danfes:
        source = json.loads(
            files[t["danfe_of"].replace("nfe/", "gabarito/").replace(".xml", ".json")]
        )
        assert t["expected_fields"] == source["expected_fields"]
        assert t["injected_errors"] == source["injected_errors"]
        text = PdfReader(io.BytesIO(files[t["file"]])).pages[0].extract_text()
        key = t["expected_fields"]["access_key"]
        assert " ".join(key[i : i + 4] for i in range(0, 44, 4)) in text


def test_scanned_copies_are_image_only_and_keep_the_boleto_fields(
    supplier_orders: list[SupplierOrder],
) -> None:
    files = _files(supplier_orders)
    scans = [json.loads(c) for n, c in files.items() if n.startswith("gabarito/escaneado_")]
    assert scans
    for t in scans:
        original = json.loads(
            files[t["scan_of"].replace("boleto/", "gabarito/").replace(".pdf", ".json")]
        )
        assert t["expected_fields"] == original["expected_fields"]
        page = PdfReader(io.BytesIO(files[t["file"]])).pages[0]
        assert page.extract_text() == ""
        assert len(page.images) == 1
        assert -3 <= t["scan"]["rotation_degrees"] <= 3


def test_scanned_danfe_is_image_only_and_keeps_the_nfe_truth(
    supplier_orders: list[SupplierOrder],
) -> None:
    files = _files(supplier_orders)
    scans = [json.loads(c) for n, c in files.items() if n.startswith("gabarito/danfe_escaneado_")]
    assert scans
    for t in scans:
        original = json.loads(
            files[t["scan_of"].replace("danfe/", "gabarito/").replace(".pdf", ".json")]
        )
        assert t["kind"] == "danfe_escaneado"
        assert t["expected_fields"] == original["expected_fields"]
        assert t["injected_errors"] == original["injected_errors"]
        page = PdfReader(io.BytesIO(files[t["file"]])).pages[0]
        assert page.extract_text() == ""
        assert len(page.images) == 1
        assert -3 <= t["scan"]["rotation_degrees"] <= 3


def test_scan_pdf_keeps_every_page() -> None:
    pages = 2
    pdf = FPDF()
    for _ in range(pages):
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        pdf.cell(text="page")
    scan = scan_pdf(bytes(pdf.output()), random.Random(1))  # noqa: S311  # reproducible test data
    assert len(PdfReader(io.BytesIO(scan.pdf)).pages) == pages
