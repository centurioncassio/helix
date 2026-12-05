"""Persist domain actions into the append-only trail (I11, T10)."""

from sqlalchemy.orm import Session

from helix.adapters.db.models import ActionRow
from helix.domain.audit import Action


def record_action(session: Session, action: Action, correlation_id: str) -> ActionRow:
    if not correlation_id.strip():
        raise ValueError("action requires a correlation_id (T10)")
    row = ActionRow(
        entity=action.entity.value,
        entity_id=action.entity_id,
        kind=action.kind.value,
        from_state=action.from_state,
        to_state=action.to_state,
        at=action.at,
        user_id=action.user.id if action.user else None,
        user_role=action.user.role.value if action.user else None,
        reason=action.reason,
        before=dict(action.before),
        after=dict(action.after),
        correlation_id=correlation_id,
    )
    session.add(row)
    return row
