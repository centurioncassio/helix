"""Users, actions and the append-only audit trail (I10, I11)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType

from helix.domain.errors import InvariantViolationError


class Role(StrEnum):
    ANALYST = "analyst"
    MANAGER = "manager"


@dataclass(frozen=True, slots=True)
class User:
    id: str
    name: str
    role: Role


class ActionKind(StrEnum):
    SYSTEM = "system"
    CORRECT = "correct"
    REJECT = "reject"
    APPROVE = "approve"
    REFUSE = "refuse"


class EntityKind(StrEnum):
    DOCUMENT = "document"
    PAYABLE = "payable"


_EMPTY: Mapping[str, object] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class Action:
    """Immutable record of one state transition (I11)."""

    entity: EntityKind
    entity_id: str
    kind: ActionKind
    from_state: str | None
    to_state: str
    at: datetime
    user: User | None = None
    reason: str | None = None
    before: Mapping[str, object] = field(default=_EMPTY)
    after: Mapping[str, object] = field(default=_EMPTY)

    def __post_init__(self) -> None:
        if self.kind is ActionKind.SYSTEM and self.user is not None:
            raise InvariantViolationError("system action must not carry a user")
        if self.kind is not ActionKind.SYSTEM and self.user is None:
            raise InvariantViolationError("user action requires a user")
        if self.kind in (ActionKind.REJECT, ActionKind.REFUSE) and not (
            self.reason and self.reason.strip()
        ):
            raise InvariantViolationError("reject/refuse requires a reason (I10)")
        object.__setattr__(self, "before", MappingProxyType(dict(self.before)))
        object.__setattr__(self, "after", MappingProxyType(dict(self.after)))


class AuditTrail:
    """Append-only sequence of actions: nothing is ever changed or removed (I11)."""

    __slots__ = ("_actions",)

    def __init__(self) -> None:
        self._actions: list[Action] = []

    def record(self, action: Action) -> None:
        self._actions.append(action)

    @property
    def actions(self) -> tuple[Action, ...]:
        return tuple(self._actions)

    def for_entity(self, entity: EntityKind, entity_id: str) -> tuple[Action, ...]:
        return tuple(a for a in self._actions if a.entity is entity and a.entity_id == entity_id)
