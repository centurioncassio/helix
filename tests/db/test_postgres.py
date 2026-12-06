"""Append-only trail on real Postgres (ADR-0006): skipped locally without a URL, required in CI."""

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from helix.adapters.db.audit import record_action
from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import ActionRow
from helix.domain.audit import Action, ActionKind, EntityKind, Role, User

_ROOT = Path(__file__).resolve().parents[2]
_URL = os.environ.get("HELIX_TEST_POSTGRES_URL")

# In CI (CI=true) the test never skips: a missing URL fails the fixture.
pytestmark = pytest.mark.skipif(
    not _URL and not os.environ.get("CI"), reason="HELIX_TEST_POSTGRES_URL not set"
)


def _alembic(url: str) -> Config:
    config = Config(_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(_ROOT / "migrations"))
    config.attributes["url"] = url
    return config


@pytest.fixture
def engine() -> Iterator[Engine]:
    assert _URL is not None
    config = _alembic(_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = make_engine(_URL)
    yield engine
    engine.dispose()
    command.downgrade(config, "base")


@pytest.mark.parametrize(
    "statement",
    ["UPDATE actions SET reason = 'apagado'", "DELETE FROM actions"],
)
def test_postgres_trail_refuses_update_and_delete(engine: Engine, statement: str) -> None:
    action = Action(
        entity=EntityKind.DOCUMENT,
        entity_id="doc-1",
        kind=ActionKind.REJECT,
        from_state="exception",
        to_state="rejected",
        at=datetime(2026, 12, 5, 12, 0, tzinfo=UTC),
        user=User(id="u1", name="Ana", role=Role.ANALYST),
        reason="valor divergente",
        before={"total": "10.00"},
    )
    with Session(engine) as session, session.begin():
        record_action(session, action, "corr-1")
    with engine.begin() as conn, pytest.raises(DatabaseError, match="append-only"):
        conn.execute(text(statement))
    with Session(engine) as session:
        row = session.scalars(select(ActionRow)).one()
    assert row.reason == "valor divergente"
