import dataclasses

import pytest

from helix.domain.audit import Action, ActionKind, AuditTrail, EntityKind
from helix.domain.errors import InvariantViolationError

from .conftest import ANALYST, AT


def _action(**kw: object) -> Action:
    base: dict[str, object] = {
        "entity": EntityKind.DOCUMENT,
        "entity_id": "d1",
        "kind": ActionKind.SYSTEM,
        "from_state": None,
        "to_state": "received",
        "at": AT,
    }
    base.update(kw)
    return Action(**base)  # type: ignore[arg-type]  # test builds kwargs dynamically


def test_action_is_immutable() -> None:
    a = _action()
    with pytest.raises(dataclasses.FrozenInstanceError):
        a.to_state = "x"  # type: ignore[misc]  # asserting immutability
    with pytest.raises(TypeError):
        a.before["k"] = 1  # type: ignore[index]  # asserting read-only mapping


def test_system_action_without_user_and_user_action_with_user() -> None:
    with pytest.raises(InvariantViolationError):
        _action(user=ANALYST)
    with pytest.raises(InvariantViolationError):
        _action(kind=ActionKind.APPROVE)


@pytest.mark.parametrize("kind", [ActionKind.REJECT, ActionKind.REFUSE])
def test_reject_and_refuse_require_reason(kind: ActionKind) -> None:
    with pytest.raises(InvariantViolationError):
        _action(kind=kind, user=ANALYST, reason=" ")


def test_trail_is_append_only() -> None:
    trail = AuditTrail()
    trail.record(_action())
    trail.record(_action(entity_id="d2"))
    snapshot = trail.actions
    assert isinstance(snapshot, tuple)
    assert len(snapshot) == 2
    assert not hasattr(trail, "remove")
    assert len(trail.for_entity(EntityKind.DOCUMENT, "d2")) == 1
