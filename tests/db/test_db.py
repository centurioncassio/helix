from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, func, inspect, select, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from helix.adapters.db.audit import record_action
from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import ActionRow, OrderItemRow, OrderRow, SupplierRow
from helix.adapters.db.seed import seed_orders
from helix.domain.audit import Action, ActionKind, EntityKind, Role, User
from helix.generator.olist import SupplierOrder

_ROOT = Path(__file__).resolve().parents[2]


def _alembic(url: str) -> Config:
    config = Config(_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(_ROOT / "migrations"))
    config.attributes["url"] = url
    return config


@pytest.fixture
def url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'helix.db'}"


@pytest.fixture
def engine(url: str) -> Iterator[Engine]:
    command.upgrade(_alembic(url), "head")
    engine = make_engine(url)
    yield engine
    engine.dispose()


def _action(entity_id: str = "doc-1") -> Action:
    return Action(
        entity=EntityKind.DOCUMENT,
        entity_id=entity_id,
        kind=ActionKind.REJECT,
        from_state="exception",
        to_state="rejected",
        at=datetime(2026, 12, 5, 12, 0, tzinfo=UTC),
        user=User(id="u1", name="Ana", role=Role.ANALYST),
        reason="valor divergente",
        before={"total": "10.00"},
    )


def test_upgrade_head_on_empty_database(engine: Engine) -> None:
    tables = set(inspect(engine).get_table_names())
    assert {"suppliers", "orders", "order_items", "actions"} <= tables
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"


def test_downgrade_to_base_removes_schema(engine: Engine, url: str) -> None:
    command.downgrade(_alembic(url), "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}


def test_action_is_persisted_with_correlation_id(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        record_action(session, _action(), "corr-1")
    with Session(engine) as session:
        row = session.scalars(select(ActionRow)).one()
    assert (row.kind, row.user_id, row.reason) == ("reject", "u1", "valor divergente")
    assert (row.before, row.after, row.correlation_id) == ({"total": "10.00"}, {}, "corr-1")


def test_blank_correlation_id_is_rejected(engine: Engine) -> None:
    with Session(engine) as session, pytest.raises(ValueError, match="correlation_id"):
        record_action(session, _action(), " ")


@pytest.mark.parametrize(
    "statement",
    ["UPDATE actions SET reason = 'apagado'", "DELETE FROM actions"],
)
def test_trail_refuses_update_and_delete(engine: Engine, statement: str) -> None:
    with Session(engine) as session, session.begin():
        record_action(session, _action(), "corr-1")
    with engine.begin() as conn, pytest.raises(DatabaseError, match="append-only"):
        conn.execute(text(statement))
    with Session(engine) as session:
        row = session.scalars(select(ActionRow)).one()
    assert row.reason == "valor divergente"


def test_seed_loads_every_supplier_order(
    engine: Engine, supplier_orders: list[SupplierOrder]
) -> None:
    assert seed_orders(engine, supplier_orders) == len(supplier_orders)
    seed_orders(engine, supplier_orders)  # re-running replaces, never duplicates
    with Session(engine) as session:
        orders = session.scalar(select(func.count()).select_from(OrderRow))
        items = session.scalar(select(func.count()).select_from(OrderItemRow))
        suppliers = session.scalar(select(func.count()).select_from(SupplierRow))
        first = session.get(OrderRow, (supplier_orders[0].order_id, supplier_orders[0].seller_id))
    assert orders == len(supplier_orders)
    assert items == sum(len(o.items) for o in supplier_orders)
    assert suppliers == len({o.seller_id for o in supplier_orders})
    assert first is not None
    assert first.expected_value == supplier_orders[0].expected_value


@pytest.mark.parametrize("value", ["10.00", "0.10", "1234.500"])
def test_money_keeps_decimal_places(engine: Engine, value: str) -> None:
    supplier = SupplierRow(
        seller_id="s1",
        cnpj="00000000000191",
        name="Fornecedor",
        state="SP",
        bank_code="001",
        bank_name="Banco",
    )
    order = OrderRow(
        order_id="o1",
        seller_id="s1",
        purchased_at=datetime(2026, 12, 5),
        installments=1,
        expected_value=Decimal(value),
    )
    with Session(engine) as session, session.begin():
        session.add(supplier)
        session.flush()
        session.add(order)
    with Session(engine) as session:
        stored = session.scalars(select(OrderRow)).one().expected_value
    assert str(stored) == value
