"""Domain errors."""


class DomainError(Exception):
    """A business rule was violated."""


class IllegalTransitionError(DomainError):
    """A state transition outside the documented state machine was attempted."""


class InvariantViolationError(DomainError):
    """An invariant from docs/domain.md (I1-I12) would be broken."""
