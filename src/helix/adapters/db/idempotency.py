"""Idempotency-Key store: the first response of an action is kept and replayed (ADR-0011)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from helix.adapters.db.models import IdempotencyRow


@dataclass(frozen=True, slots=True)
class StoredResponse:
    scope: str
    status: int
    body: dict[str, Any]


def find_response(engine: Engine, user_id: str, key: str) -> StoredResponse | None:
    """Keys are scoped per user: another user's identical key is a different entry."""
    with Session(engine) as session:
        row = session.get(IdempotencyRow, (user_id, key))
        return None if row is None else StoredResponse(row.scope, row.status, row.body)


def save_response(
    engine: Engine,
    user_id: str,
    key: str,
    scope: str,
    status: int,
    body: dict[str, Any],
    at: datetime,
) -> StoredResponse:
    """Keep the response; if another request stored the key first, return that one instead."""
    try:
        with Session(engine) as session, session.begin():
            session.add(
                IdempotencyRow(
                    user_id=user_id, key=key, scope=scope, status=status, body=body, created_at=at
                )
            )
    except IntegrityError:
        winner = find_response(engine, user_id, key)
        if winner is None:
            raise
        return winner
    return StoredResponse(scope, status, body)
