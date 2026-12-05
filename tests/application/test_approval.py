from collections.abc import Iterator
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import ActionRow, PayableRow
from helix.adapters.db.payables import (
    ConflictingPayableError,
    StalePayableError,
    commit_payable_transition,
    load_payable,
    load_payables_of,
)
from helix.adapters.extraction.nfe_xml import read_nfe, to_invoice
from helix.application.approval import (
    LIMIT_ENV,
    approval_limit,
    auto_decide_payable,
    persist_payables,
)
from helix.application.reconcile_nfe import NfeOutcome, order_lookup, reconcile_nfe
from helix.domain.document import DocumentState
from helix.domain.payable import Payable, PayableState

from .test_reconcile_nfe import AT, DEMO, _catalog, _doc, _truths

_ROOT = Path(__file__).resolve().parents[2]
P = PayableState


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


def _clean_outcome(doc_id: str = "n1") -> tuple[NfeOutcome, dict[str, object]]:
    truth = next(t for t in _truths() if not t["injected_errors"])
    data = (DEMO / truth["file"]).read_bytes()
    invoice, problems = to_invoice(read_nfe(data))
    find = order_lookup(_catalog(_truths()))
    outcome = reconcile_nfe(_doc(data, doc_id), invoice, problems, find, set(), AT)
    assert outcome.document.state is DocumentState.RECONCILED
    return outcome, truth["expected_fields"]


def _ready(engine: Engine, amount: Decimal, corrected: bool = False) -> Payable:
    """Persist one payable and force it to READY (boleto matching is #20)."""
    outcome, _ = _clean_outcome()
    first = outcome.payables[0]
    p = replace(first, installment=replace(first.installment, amount=amount))
    birth = next(a for a in outcome.actions if a.entity_id == p.id)
    persist_payables(engine, replace(outcome, payables=(p,), actions=(birth,)))
    with Session(engine) as s, s.begin():
        row = s.get_one(PayableRow, p.id)
        row.state = P.READY.value
        row.corrected_by = ["u-analyst"] if corrected else []
    loaded = load_payable(engine, p.id)
    assert loaded is not None
    return loaded


def test_clean_nfe_persists_one_payable_per_installment_summing_to_total_i4(
    engine: Engine,
) -> None:
    outcome, fields = _clean_outcome()
    persist_payables(engine, outcome)
    stored = load_payables_of(engine, outcome.document.id)
    dups = fields["duplicatas"]
    assert isinstance(dups, list)
    assert len(stored) == len(dups)
    assert sum((p.amount for p in stored), Decimal(0)) == Decimal(str(fields["total"]))
    assert [(p.installment.number, str(p.amount)) for p in stored] == [
        (d["number"], d["amount"]) for d in dups
    ]
    assert all(p.state is P.AWAITING_BOLETO for p in stored)
    with Session(engine) as s:
        births = s.scalars(select(ActionRow).where(ActionRow.entity == "payable")).all()
    assert len(births) == len(dups)
    assert {b.correlation_id for b in births} == {outcome.document.id}


def test_reprocessing_the_same_nfe_stores_no_duplicate(engine: Engine) -> None:
    outcome, _ = _clean_outcome()
    persist_payables(engine, outcome)
    persist_payables(engine, outcome)
    with Session(engine) as s:
        rows = s.scalars(select(PayableRow)).all()
        births = s.scalars(select(ActionRow).where(ActionRow.entity == "payable")).all()
    assert len(rows) == len(births) == len(outcome.payables)


def test_same_installment_with_different_amount_is_an_error_not_discarded(engine: Engine) -> None:
    outcome, _ = _clean_outcome()
    persist_payables(engine, outcome)
    first, birth = outcome.payables[0], outcome.actions[2]
    changed = replace(first, installment=replace(first.installment, amount=first.amount + 1))
    with pytest.raises(ConflictingPayableError):
        persist_payables(engine, replace(outcome, payables=(changed,), actions=(birth,)))
    assert load_payable(engine, first.id) == first


LIMIT = Decimal("1000.00")


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Decimal("999.99"), P.APPROVED),
        (Decimal("1000.00"), P.APPROVED),
        (Decimal("1000.01"), P.AWAITING_APPROVAL),
    ],
)
def test_i7_authority_limit_boundary(engine: Engine, amount: Decimal, expected: P) -> None:
    p = _ready(engine, amount)
    assert auto_decide_payable(engine, p.id, LIMIT, AT).state is expected
    stored = load_payable(engine, p.id)
    assert stored is not None and stored.state is expected
    with Session(engine) as s:
        last = s.scalars(
            select(ActionRow).where(ActionRow.entity_id == p.id).order_by(ActionRow.id.desc())
        ).first()
    assert last is not None and last.to_state == expected.value and last.user_id is None


def test_corrected_payable_within_limit_goes_to_human(engine: Engine) -> None:
    p = _ready(engine, Decimal("10.00"), corrected=True)
    assert auto_decide_payable(engine, p.id, LIMIT, AT).state is P.AWAITING_APPROVAL


def test_replayed_decision_is_rejected(engine: Engine) -> None:
    p = _ready(engine, Decimal("10.00"))
    t = p.auto_decide(LIMIT, AT)
    commit_payable_transition(engine, p, t)
    with pytest.raises(StalePayableError):
        commit_payable_transition(engine, p, t)


def test_unknown_payable_is_lookup_error(engine: Engine) -> None:
    with pytest.raises(LookupError):
        auto_decide_payable(engine, "nope", LIMIT, AT)


def test_limit_from_env_is_exact_decimal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(LIMIT_ENV, "1000.00")
    assert approval_limit() == Decimal("1000.00")


@pytest.mark.parametrize("raw", ["", "abc", "-1", "NaN"])
def test_invalid_limit_is_refused(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv(LIMIT_ENV, raw)
    with pytest.raises(ValueError, match=LIMIT_ENV):
        approval_limit()
