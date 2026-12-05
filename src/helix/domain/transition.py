"""Result of a state transition: the new entity plus its audit action (I11)."""

from dataclasses import dataclass

from helix.domain.audit import Action


@dataclass(frozen=True, slots=True)
class Transition[T]:
    entity: T
    action: Action
