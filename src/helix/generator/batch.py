"""Seeded NF-e, DANFE, boleto and scanned batch with injected errors and one ground truth per
file (ADR-0007)."""

import hashlib
import json
import random
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any

from helix.generator.boleto import STYLES, BoletoSpec, boleto_rows, render_boleto
from helix.generator.danfe import render_danfe
from helix.generator.identity import VERTEX_CNPJ, supplier_for
from helix.generator.nfe import NfeResult, NfeSpec, render_nfe, validate_against_xsd
from helix.generator.olist import SupplierOrder
from helix.generator.scan import scan_pdf, scan_rows

DEFAULT_SEED = 7
DEFAULT_COUNT = 100
_CYCLE = 20
_DUPLICATE_SLOT = 8  # the document at this slot of each cycle is resent right after


class InjectedError(StrEnum):
    VALUE_MISMATCH = "valor_divergente"
    INVALID_CNPJ = "cnpj_invalido"
    UNKNOWN_ORDER = "pedido_inexistente"
    DUPLICATE = "duplicado"
    INCOHERENT_DATE = "data_incoerente"
    BOLETO_VALUE_MISMATCH = "boleto_valor_divergente"
    BOLETO_DUE_MISMATCH = "boleto_vencimento_divergente"


_RULES = {
    InjectedError.VALUE_MISMATCH: "C01",
    InjectedError.INVALID_CNPJ: "R01",
    InjectedError.UNKNOWN_ORDER: "C01",
    InjectedError.DUPLICATE: "C03",
    InjectedError.INCOHERENT_DATE: "R07",
    InjectedError.BOLETO_VALUE_MISMATCH: "C02",
    InjectedError.BOLETO_DUE_MISMATCH: "C02",
}
_SLOT_ERRORS = {
    0: InjectedError.VALUE_MISMATCH,
    1: InjectedError.INVALID_CNPJ,
    2: InjectedError.UNKNOWN_ORDER,
    3: InjectedError.INCOHERENT_DATE,
}

_BOLETO_CYCLE = 10
_BOLETO_SLOT_ERRORS = {
    3: InjectedError.BOLETO_VALUE_MISMATCH,
    7: InjectedError.BOLETO_DUE_MISMATCH,
}
_SCAN_CYCLE = 4
_SCAN_SLOT = 1  # this boleto of each cycle also gets a scanned copy
_DANFE_SCAN_CYCLE = 4
_DANFE_SCAN_SLOT = 2  # this DANFE of each cycle also gets a scanned copy


@dataclass(frozen=True)
class GeneratedFile:
    name: str
    content: bytes


def _order_ref(order_id: str) -> str:
    return order_id[:15]


def _break_cnpj(cnpj: str) -> str:
    return cnpj[:13] + str((int(cnpj[13]) + 1) % 10)


def _fake_order_id(order_id: str, known: frozenset[str], seed: int) -> str:
    candidate = hashlib.sha256(f"{seed}:unknown:{order_id}".encode()).hexdigest()[:32]
    while _order_ref(candidate) in known:
        candidate = hashlib.sha256(candidate.encode()).hexdigest()[:32]
    return candidate


def _spec(
    order: SupplierOrder,
    index: int,
    rng: random.Random,
    seed: int,
    known_refs: frozenset[str],
    error: InjectedError | None,
) -> tuple[NfeSpec, dict[str, Any]]:
    supplier = supplier_for(order.seller_id, seed)
    issued = order.purchased_at + timedelta(days=rng.randint(1, 5), seconds=rng.randint(0, 3600))
    code = f"{rng.randrange(10**8):08d}"
    ref_id = order.order_id
    delta = Decimal("0.00")
    if error is InjectedError.VALUE_MISMATCH:
        delta = Decimal(rng.randint(1, 5000)) / 100
    elif error is InjectedError.INVALID_CNPJ:
        supplier = replace(supplier, cnpj=_break_cnpj(supplier.cnpj))
    elif error is InjectedError.UNKNOWN_ORDER:
        ref_id = _fake_order_id(order.order_id, known_refs, seed)
    elif error is InjectedError.INCOHERENT_DATE:
        issued = order.purchased_at - timedelta(days=rng.randint(10, 30))
    spec = NfeSpec(
        order=order,
        supplier=supplier,
        number=index + 1,
        code=code,
        issued_at=issued.replace(microsecond=0),
        order_ref=_order_ref(ref_id),
        order_note=f"Pedido {ref_id}",
        value_delta=delta,
    )
    return spec, {"order_reference": ref_id}


def _truth(
    name: str, spec: NfeSpec, result: NfeResult, errors: list[InjectedError], extra: dict[str, Any]
) -> dict[str, Any]:
    order = spec.order
    return {
        "file": name,
        "kind": "nfe",
        "supplier": {
            "seller_id": spec.supplier.seller_id,
            "cnpj": spec.supplier.cnpj,
            "name": spec.supplier.name,
            "bank_code": spec.supplier.bank_code,
            "bank_name": spec.supplier.bank_name,
            "fictitious": True,
        },
        "expected_fields": {
            "issuer_cnpj": spec.supplier.cnpj,
            "recipient_cnpj": VERTEX_CNPJ,
            "number": str(spec.number),
            "series": "1",
            "access_key": result.access_key,
            "issued_at": f"{spec.issued_at:%Y-%m-%dT%H:%M:%S}",
            "total": f"{result.total:.2f}",
            "order_reference": spec.order_ref,
            "duplicatas": [
                {"number": n, "due_date": d, "amount": f"{v:.2f}"} for n, d, v in result.duplicatas
            ],
        },
        "source_order": {
            "order_id": order.order_id,
            "seller_id": order.seller_id,
            "purchased_at": f"{order.purchased_at:%Y-%m-%dT%H:%M:%S}",
            "expected_value": f"{order.expected_value:.2f}",
        },
        "injected_errors": [{"kind": e.value, "rule": _RULES[e]} for e in errors],
        **extra,
    }


def _dump(data: dict[str, Any]) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _boletos(
    spec: NfeSpec,
    result: NfeResult,
    nfe_file: str,
    counter: int,
    rng: random.Random,
    scan_rng: random.Random,
) -> list[GeneratedFile]:
    """One boleto per duplicata of a clean NF-e, in 3 styles; in each 10 boletos slots 3 and 7
    diverge (C02); every 4th boleto also gets a scanned copy with the same expected fields."""
    files: list[GeneratedFile] = []
    for offset, (number, due_text, amount) in enumerate(result.duplicatas):
        index = counter + offset
        error = _BOLETO_SLOT_ERRORS.get(index % _BOLETO_CYCLE)
        due = date.fromisoformat(due_text)
        printed_amount, printed_due = amount, due
        if error is InjectedError.BOLETO_VALUE_MISMATCH:
            printed_amount = amount + Decimal(rng.randint(1, 5000)) / 100
        elif error is InjectedError.BOLETO_DUE_MISMATCH:
            printed_due = due + timedelta(days=rng.randint(1, 15))
        boleto = BoletoSpec(
            supplier=spec.supplier,
            amount=printed_amount,
            due_date=printed_due,
            document_date=spec.issued_at.date(),
            document_number=f"{spec.number}/{number}",
            order_id=spec.order.order_id,
            free_field=f"{rng.randrange(10**25):025d}",
            style=index % STYLES,
        )
        rendered = render_boleto(boleto)
        name = f"boleto_{index:04d}"
        truth = {
            "file": f"boleto/{name}.pdf",
            "kind": "boleto",
            "style": boleto.style,
            "expected_fields": {
                "digitable_line": rendered.digitable_line,
                "beneficiary_cnpj": spec.supplier.cnpj,
                "amount": f"{printed_amount:.2f}",
                "due_date": printed_due.isoformat(),
                "document_number": boleto.document_number,
                "order_id": boleto.order_id,
            },
            "duplicata": {
                "nfe_file": nfe_file,
                "number": number,
                "amount": f"{amount:.2f}",
                "due_date": due_text,
            },
            "expected_outcome": "exception" if error else "matched",
            "injected_errors": [{"kind": error.value, "rule": _RULES[error]}] if error else [],
        }
        files.append(GeneratedFile(f"boleto/{name}.pdf", rendered.pdf))
        files.append(GeneratedFile(f"gabarito/{name}.json", _dump(truth)))
        if index % _SCAN_CYCLE == _SCAN_SLOT:
            scan = scan_rows(boleto_rows(boleto, rendered.digitable_line), scan_rng)
            scanned = f"escaneado_{name}"
            scan_truth = {
                **truth,
                "file": f"escaneado/{scanned}.pdf",
                "kind": "boleto_escaneado",
                "scan_of": f"boleto/{name}.pdf",
                "scan": {
                    "rotation_degrees": scan.rotation,
                    "noise": scan.noise,
                    "blur_radius": scan.blur,
                    "jpeg_quality": scan.jpeg_quality,
                },
            }
            files.append(GeneratedFile(f"escaneado/{scanned}.pdf", scan.pdf))
            files.append(GeneratedFile(f"gabarito/{scanned}.json", _dump(scan_truth)))
    return files


def generate_batch(
    orders: list[SupplierOrder], seed: int = DEFAULT_SEED, count: int = DEFAULT_COUNT
) -> list[GeneratedFile]:
    """Files for `count` NF-e (plus resends); same inputs and seed always give the same bytes."""
    rng = random.Random(seed)  # noqa: S311  # reproducible data generation, not security
    # Own stream, so adding boletos never changes the NF-e bytes of a given seed.
    boleto_rng = random.Random(f"{seed}:boleto")  # noqa: S311  # reproducible data, not security
    scan_rng = random.Random(f"{seed}:scan")  # noqa: S311  # reproducible data, not security
    danfe_scan_rng = random.Random(f"{seed}:scan_danfe")  # noqa: S311  # reproducible data
    boleto_count = 0
    known_refs = frozenset(_order_ref(o.order_id) for o in orders)
    chosen = rng.sample(orders, count)
    files: list[GeneratedFile] = []
    for index, order in enumerate(chosen):
        error = _SLOT_ERRORS.get(index % _CYCLE)
        spec, extra = _spec(order, index, rng, seed, known_refs, error)
        result = render_nfe(spec)
        problems = validate_against_xsd(result.xml)
        if problems:
            raise ValueError(f"nfe {index} invalid against XSD: {problems[0]}")
        name = f"nfe_{index:04d}"
        content = result.xml.encode()
        errors = [error] if error else []
        files.append(GeneratedFile(f"nfe/{name}.xml", content))
        files.append(
            GeneratedFile(
                f"gabarito/{name}.json",
                _dump(_truth(f"nfe/{name}.xml", spec, result, errors, extra)),
            )
        )
        danfe = f"danfe_{index:04d}"
        danfe_truth = _truth(f"danfe/{danfe}.pdf", spec, result, errors, extra)
        danfe_truth["kind"] = "danfe"
        danfe_truth["danfe_of"] = f"nfe/{name}.xml"
        danfe_pdf = render_danfe(result.xml)
        files.append(GeneratedFile(f"danfe/{danfe}.pdf", danfe_pdf))
        files.append(GeneratedFile(f"gabarito/{danfe}.json", _dump(danfe_truth)))
        if index % _DANFE_SCAN_CYCLE == _DANFE_SCAN_SLOT:
            scan = scan_pdf(danfe_pdf, danfe_scan_rng)
            scanned = f"danfe_escaneado_{index:04d}"
            scan_truth = {
                **danfe_truth,
                "file": f"escaneado/{scanned}.pdf",
                "kind": "danfe_escaneado",
                "scan_of": f"danfe/{danfe}.pdf",
                "scan": {
                    "rotation_degrees": scan.rotation,
                    "noise": scan.noise,
                    "blur_radius": scan.blur,
                    "jpeg_quality": scan.jpeg_quality,
                },
            }
            files.append(GeneratedFile(f"escaneado/{scanned}.pdf", scan.pdf))
            files.append(GeneratedFile(f"gabarito/{scanned}.json", _dump(scan_truth)))
        if not errors:
            boletos = _boletos(spec, result, f"nfe/{name}.xml", boleto_count, boleto_rng, scan_rng)
            boleto_count += sum(f.name.startswith("boleto/") for f in boletos)
            files.extend(boletos)
        if index % _CYCLE == _DUPLICATE_SLOT:
            dup = f"nfe_{index:04d}_reenvio"
            truth = _truth(f"nfe/{dup}.xml", spec, result, [InjectedError.DUPLICATE], extra)
            truth["duplicate_of"] = f"nfe/{name}.xml"
            files.append(GeneratedFile(f"nfe/{dup}.xml", content))
            files.append(GeneratedFile(f"gabarito/{dup}.json", _dump(truth)))
    return files


def write_batch(files: list[GeneratedFile], out_dir: Path) -> None:
    for f in files:
        path = out_dir / f.name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f.content)
