"""Money helpers: always Decimal, never float."""

from decimal import Decimal

from helix.domain.errors import InvariantViolationError

ZERO_TOLERANCE = Decimal("0.00")


def require_money(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal):
        raise InvariantViolationError(f"{name} must be Decimal")
    if not value.is_finite() or value < 0:
        raise InvariantViolationError(f"{name} must be a finite, non-negative amount")
    return value


def within_tolerance(a: Decimal, b: Decimal, tolerance: Decimal = ZERO_TOLERANCE) -> bool:
    require_money(tolerance, "tolerance")
    return abs(require_money(a, "a") - require_money(b, "b")) <= tolerance
