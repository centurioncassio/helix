"""#27: the demo batch through the real path (upload -> worker -> rules -> payables -> approval)."""

import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from helix.adapters.db.engine import make_engine
from helix.adapters.db.extractions import latest_extraction
from helix.adapters.db.models import (
    ActionRow,
    DocumentRow,
    ExtractionRow,
    OrderRow,
    PayableRow,
    SupplierRow,
)
from helix.adapters.extraction.llm.provider import RecordedProvider
from helix.adapters.extraction.readers import default_readers, scanned_reader
from helix.adapters.ingestion.upload import ingest_upload
from helix.application.process_document import Processor
from helix.application.verify_trail import verify_trail
from helix.application.worker import RetryPolicy, run_once
from helix.domain.document import DocumentKind
from helix.domain.extraction import parse_boleto
from helix.generator.batch import DEFAULT_SEED
from helix.generator.boleto import BoletoSpec, render_boleto
from helix.generator.identity import supplier_for

from .test_reconcile_nfe import AT, DEMO

_ROOT = Path(__file__).resolve().parents[2]
LIMIT = Decimal("150.00")


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    url = f"sqlite:///{tmp_path / 'helix.db'}"
    config = Config(_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(_ROOT / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "head")
    engine = make_engine(url)
    yield engine
    engine.dispose()


def _truths() -> dict[str, dict[str, Any]]:
    return {
        Path(t["file"]).name: t
        for t in (
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((DEMO / "gabarito").glob("*.json"))
        )
        # DANFE and scanned copies need the AI extractor; this pipeline reads XML and native PDF.
        if t["kind"] in {"nfe", "boleto"}
    }


def _seed_orders(engine: Engine, truths: dict[str, dict[str, Any]]) -> None:
    with Session(engine) as s, s.begin():
        orders = {
            t["source_order"]["order_id"]: t["source_order"]
            for t in truths.values()
            if t["kind"] == "nfe"
        }
        for seller in sorted({o["seller_id"] for o in orders.values()}):
            sup = supplier_for(seller, DEFAULT_SEED)
            s.add(
                SupplierRow(
                    seller_id=seller,
                    cnpj=sup.cnpj,
                    name=sup.name,
                    state="SP",
                    bank_code=sup.bank_code,
                    bank_name=sup.bank_name,
                )
            )
        s.flush()
        for o in orders.values():
            s.add(
                OrderRow(
                    order_id=o["order_id"],
                    seller_id=o["seller_id"],
                    purchased_at=datetime.fromisoformat(o["purchased_at"]),
                    installments=1,
                    expected_value=Decimal(o["expected_value"]),
                )
            )


def _upload(engine: Engine, storage: Path, names: list[str]) -> set[str]:
    """Upload in order; return the names ingestion recognised as resends (I1)."""
    resent: set[str] = set()
    with Session(engine) as s, s.begin():
        for i, name in enumerate(names):
            kind = DocumentKind.NFE if name.startswith("nfe") else DocumentKind.BOLETO
            folder = "nfe" if kind is DocumentKind.NFE else "boleto"
            data = (DEMO / folder / name).read_bytes()
            r = ingest_upload(s, storage, data, name, kind, AT + timedelta(seconds=i))
            if r.resent:
                resent.add(name)
    return resent


def _drain(engine: Engine, processor: Processor) -> int:
    steps = 0
    while run_once(engine, "w1", processor.step(), AT, RetryPolicy()) is not None:
        steps += 1
    return steps


def _order(names: list[str]) -> list[str]:
    """Arrival order: NF-e by file (a resend after its original), then the boletos."""
    return sorted(names, key=lambda n: (not n.startswith("nfe"), n.replace("_reenvio", "~")))


def test_demo_batch_end_to_end_matches_gabarito_and_reprocessing_duplicates_nothing(
    engine: Engine, tmp_path: Path
) -> None:
    truths = _truths()
    _seed_orders(engine, truths)
    storage = tmp_path / "storage"
    processor = Processor(engine, storage, default_readers(), LIMIT)
    names = _order(list(truths))
    resent = _upload(engine, storage, names)
    assert _drain(engine, processor) == len(names) - len(resent)

    with Session(engine) as s:
        docs = {d.original_name: d for d in s.scalars(select(DocumentRow))}
        payables = list(s.scalars(select(PayableRow)))
        trail = list(s.scalars(select(ActionRow).where(ActionRow.entity == "payable")))

    expected: Counter[str] = Counter()
    detected: Counter[str] = Counter()
    false_positive = 0
    for name, truth in truths.items():
        rules = {e["rule"] for e in truth["injected_errors"]}
        expected.update(rules)
        if name in resent:  # byte-identical resend: refused at upload as C03/I1
            detected.update(rules & {"C03"})
            continue
        doc = docs[name]
        codes = {f["code"] for f in doc.findings}
        detected.update(rules & codes)
        if not rules:
            false_positive += doc.state == "exception"
            clean_state = "reconciled"
            assert doc.state == clean_state, (name, doc.findings)
        else:
            assert doc.state == "exception", name

    clean_dups = [
        Decimal(d["amount"])
        for t in truths.values()
        if t["kind"] == "nfe" and not t["injected_errors"]
        for d in t["expected_fields"]["duplicatas"]
    ]
    matched = [t for t in truths.values() if t.get("expected_outcome") == "matched"]
    states = Counter(p.state for p in payables)
    auto = sum(Decimal(t["duplicata"]["amount"]) <= LIMIT for t in matched)
    per_payable = Counter(a.entity_id for a in trail)
    complete = sum(
        per_payable[p.id] == (1 if p.state == "awaiting_boleto" else 3) for p in payables
    )
    print(
        "\nrule expected/detected:",
        {r: f"{detected[r]}/{expected[r]}" for r in sorted(expected)},
        f"\nFP={false_positive} payables={len(payables)}/{len(clean_dups)} states={dict(states)}",
        f"auto_expected={auto} trail_complete={complete}/{len(payables)} resent={len(resent)}",
    )
    assert detected == expected
    assert false_positive == 0
    assert len(payables) == len(clean_dups)
    assert states["approved"] == auto
    assert states["approved"] + states["awaiting_approval"] == len(matched)
    assert states["awaiting_boleto"] == len(clean_dups) - len(matched)
    assert complete == len(payables)
    report = verify_trail(engine, storage)
    print(f"trail: {report.complete}/{report.total} payables complete to the source file")
    assert report.total == len(payables) > 0
    assert report.broken == () and report.complete == report.total

    # Reprocess: the same batch again is recognised as resends (I1) and nothing is duplicated.
    assert _upload(engine, storage, names) == set(names)
    assert _drain(engine, processor) == 0
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(PayableRow)) == len(payables)
        assert s.scalar(select(func.count()).select_from(DocumentRow)) == len(docs)
        again = s.scalar(
            select(func.count()).select_from(ActionRow).where(ActionRow.entity == "payable")
        )
    assert again == len(trail)


def test_boleto_before_its_nfe_goes_to_exception_then_matches(
    engine: Engine, tmp_path: Path
) -> None:
    truths = _truths()
    _seed_orders(engine, truths)
    boleto = next(n for n, t in truths.items() if t.get("expected_outcome") == "matched")
    nfe = Path(truths[boleto]["duplicata"]["nfe_file"]).name
    storage = tmp_path / "storage"
    processor = Processor(engine, storage, default_readers(), LIMIT)
    _upload(engine, storage, [boleto])
    _drain(engine, processor)
    with Session(engine) as s:
        assert s.scalar(select(DocumentRow.state)) == "exception"
    _upload(engine, storage, [nfe])
    _drain(engine, processor)
    with Session(engine) as s:
        states = {
            n: st for n, st in s.execute(select(DocumentRow.original_name, DocumentRow.state))
        }
        boleto_id = s.scalar(select(DocumentRow.id).where(DocumentRow.original_name == boleto))
        matched = s.scalars(select(PayableRow).where(PayableRow.boleto_id == boleto_id)).all()
    assert states == {boleto: "reconciled", nfe: "reconciled"}
    assert len(matched) == 1 and matched[0].state in {"approved", "awaiting_approval"}


@pytest.mark.parametrize(
    ("diverges", "reconciled"),
    [("beneficiary", False), ("order", False), ("installment", False), (None, True)],
)
def test_boleto_in_c02_exception_stays_when_the_arriving_payable_is_not_a_candidate(
    engine: Engine, tmp_path: Path, diverges: str | None, reconciled: bool
) -> None:
    """#93: candidate = beneficiary + order + installment; one criterion off keeps the exception."""
    truths = _truths()
    _seed_orders(engine, truths)
    base = next(n for n, t in truths.items() if t.get("expected_outcome") == "matched")
    truth = truths[base]
    nfe = Path(truth["duplicata"]["nfe_file"]).name
    order = truths[nfe]["source_order"]
    other = next(
        t["source_order"]
        for t in truths.values()
        if t["kind"] == "nfe" and t["source_order"]["seller_id"] != order["seller_id"]
    )
    fields = truth["expected_fields"]
    seller = other["seller_id"] if diverges == "beneficiary" else order["seller_id"]
    order_id = other["order_id"] if diverges == "order" else order["order_id"]
    number = "2" if diverges == "installment" else "1"
    spec = BoletoSpec(
        supplier=supplier_for(seller, DEFAULT_SEED),
        amount=Decimal(fields["amount"]),
        due_date=date.fromisoformat(fields["due_date"]),
        document_date=date.fromisoformat(order["purchased_at"][:10]),
        document_number=f"{fields['document_number'].split('/')[0]}/{number:0>3}",
        order_id=order_id,
        free_field="1" * 25,
    )
    storage = tmp_path / "storage"
    processor = Processor(engine, storage, default_readers(), LIMIT)
    with Session(engine) as s, s.begin():
        ingest_upload(s, storage, render_boleto(spec).pdf, "boleto_x.pdf", DocumentKind.BOLETO, AT)
    _drain(engine, processor)
    with Session(engine) as s:
        doc = s.scalars(select(DocumentRow)).one()
        assert doc.state == "exception" and [f["code"] for f in doc.findings] == ["C02"]
    _upload(engine, storage, [nfe])
    _drain(engine, processor)
    with Session(engine) as s:
        boleto = s.scalars(
            select(DocumentRow).where(DocumentRow.original_name == "boleto_x.pdf")
        ).one()
        states = [
            a.to_state
            for a in s.scalars(
                select(ActionRow).where(ActionRow.entity_id == boleto.id).order_by(ActionRow.id)
            )
        ]
        matched = s.scalars(select(PayableRow).where(PayableRow.boleto_id == boleto.id)).all()
    if reconciled:
        assert boleto.state == "reconciled" and len(matched) == 1
    else:
        assert boleto.state == "exception" and not matched
        assert states[-1] == "exception" and states.count("exception") == 1


def test_resend_with_other_bytes_is_c03_by_access_key(engine: Engine, tmp_path: Path) -> None:
    truths = _truths()
    _seed_orders(engine, truths)
    name = next(n for n, t in truths.items() if t["kind"] == "nfe" and not t["injected_errors"])
    data = (DEMO / "nfe" / name).read_bytes()
    storage = tmp_path / "storage"
    processor = Processor(engine, storage, default_readers(), LIMIT)
    with Session(engine) as s, s.begin():
        ingest_upload(s, storage, data, name, DocumentKind.NFE, AT)
        ingest_upload(s, storage, data + b" ", "copy.xml", DocumentKind.NFE, AT + timedelta(1))
    assert _drain(engine, processor) == 2
    with Session(engine) as s:
        rows = {r.original_name: r for r in s.scalars(select(DocumentRow))}
        payables = s.scalar(select(func.count()).select_from(PayableRow))
    assert rows[name].state == "reconciled"
    assert rows["copy.xml"].state == "exception"
    assert [f["code"] for f in rows["copy.xml"].findings] == ["C03"]
    assert payables == len(truths[name]["expected_fields"]["duplicatas"])


def _processed_trail(engine: Engine, tmp_path: Path) -> Path:
    truths = _truths()
    _seed_orders(engine, truths)
    storage = tmp_path / "storage"
    processor = Processor(engine, storage, default_readers(), LIMIT)
    _upload(engine, storage, _order(list(truths)))
    _drain(engine, processor)
    clean = verify_trail(engine, storage)
    assert clean.broken == () and clean.total > 0
    return storage


def _nfe_with_two_payables(engine: Engine) -> tuple[str, str, set[str]]:
    with Session(engine) as s:
        by_nfe: dict[str, set[str]] = {}
        for p in s.scalars(select(PayableRow)):
            by_nfe.setdefault(p.nfe_id, set()).add(p.id)
        nfe_id = next(n for n, ids in sorted(by_nfe.items()) if len(ids) == 2)
        content_hash = s.scalar(select(DocumentRow.content_hash).where(DocumentRow.id == nfe_id))
    assert content_hash is not None
    return nfe_id, content_hash, by_nfe[nfe_id]


def test_missing_stored_file_breaks_exactly_the_titles_of_that_nfe(
    engine: Engine, tmp_path: Path
) -> None:
    storage = _processed_trail(engine, tmp_path)
    _, content_hash, titles = _nfe_with_two_payables(engine)
    (storage / content_hash).unlink()

    report = verify_trail(engine, storage)
    print(f"missing file: {report.complete}/{report.total} complete, broken={len(report.broken)}")
    assert report.complete == report.total - 2
    assert {b.payable_id for b in report.broken} == titles
    assert all("stored file missing" in b.problems[0] for b in report.broken)


def test_diverging_sha256_is_reported_for_the_titles_of_that_nfe(
    engine: Engine, tmp_path: Path
) -> None:
    storage = _processed_trail(engine, tmp_path)
    _, content_hash, titles = _nfe_with_two_payables(engine)
    path = storage / content_hash
    path.write_bytes(path.read_bytes() + b" ")

    report = verify_trail(engine, storage)
    print(f"diverging hash: {report.complete}/{report.total} complete, broken={len(report.broken)}")
    assert report.complete == report.total - 2
    assert {b.payable_id for b in report.broken} == titles
    assert all(b.problems == ("nfe: stored file does not match its hash",) for b in report.broken)


def test_document_without_events_is_reported_by_the_trail_query(
    engine: Engine, tmp_path: Path
) -> None:
    storage = _processed_trail(engine, tmp_path)
    nfe_id, _, titles = _nfe_with_two_payables(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TRIGGER actions_no_delete")
        conn.exec_driver_sql("DELETE FROM actions WHERE entity_id = ?", (nfe_id,))

    report = verify_trail(engine, storage)
    print(f"no events: {report.complete}/{report.total} complete, broken={len(report.broken)}")
    assert report.complete == report.total - 2
    assert {b.payable_id for b in report.broken} == titles
    assert all(
        b.problems == (f"nfe: document {nfe_id} has no events in the trail",) for b in report.broken
    )


def test_scanned_boletos_reconcile_by_the_same_rules_and_wrong_order_id_never_matches(
    engine: Engine, tmp_path: Path
) -> None:
    """#20: NF-e + scanned boletos (AI, offline recordings) through the boleto_excecao flow."""
    truths = _truths()
    _seed_orders(engine, truths)
    scans = {
        Path(t["file"]).name: t
        for t in (
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((DEMO / "gabarito").glob("escaneado_*.json"))
        )
    }
    provider = RecordedProvider(_ROOT / "data" / "llm_recordings")
    readers = replace(default_readers(), boleto_scanned=scanned_reader(provider))
    storage = tmp_path / "storage"
    processor = Processor(engine, storage, readers, LIMIT)
    nfes = _order([n for n, t in truths.items() if t["kind"] == "nfe"])
    resent = _upload(engine, storage, nfes)
    with Session(engine) as s, s.begin():
        for i, name in enumerate(sorted(scans), start=len(nfes)):
            data = (DEMO / "escaneado" / name).read_bytes()
            ingest_upload(s, storage, data, name, DocumentKind.BOLETO, AT + timedelta(seconds=i))
    assert _drain(engine, processor) == len(nfes) - len(resent) + len(scans)

    with Session(engine) as s:
        docs = {d.original_name: d for d in s.scalars(select(DocumentRow))}
        llm = {e.document_id for e in s.scalars(select(ExtractionRow)) if e.source == "llm"}
        payable_of = {p.boleto_id: p for p in s.scalars(select(PayableRow)) if p.boleto_id}

    tally: Counter[str] = Counter()
    for name, truth in scans.items():
        doc = docs[name]
        codes = {f["code"] for f in doc.findings}
        rules = {e["rule"] for e in truth["injected_errors"]}
        if doc.id not in llm:  # AI answer refused by schema or field checks (I2): exception
            assert doc.state == "exception" and codes, (name, doc.state)
            tally["extraction_refused"] += 1
            continue
        latest = latest_extraction(engine, doc.id)
        assert latest is not None
        got = parse_boleto(latest.fields)
        if got.order_id != truth["expected_fields"]["order_id"]:
            assert doc.state == "exception" and "C02" in codes, (name, doc.state)
            assert doc.id not in payable_of
            tally["wrong_order_id_barred" + ("_with_C02" if rules else "")] += 1
        elif rules:
            assert doc.state == "exception" and rules <= codes, (name, doc.findings)
            assert doc.id not in payable_of
            tally.update(f"detected_{r}" for r in rules)
        elif doc.state == "exception":
            tally["false_positive"] += 1
        else:
            assert doc.state == "reconciled", (name, doc.findings)
            payable = payable_of[doc.id]
            dup = truth["duplicata"]
            assert payable.nfe_id == docs[Path(dup["nfe_file"]).name].id, name
            assert payable.amount == Decimal(dup["amount"]), name
            tally["matched"] += 1
    print("\nscanned:", dict(sorted(tally.items())), f"total={len(scans)}")
    assert tally["false_positive"] == 0
    assert tally["matched"] > 0
    assert tally["wrong_order_id_barred"] + tally["wrong_order_id_barred_with_C02"] == 9
