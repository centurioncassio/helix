"""Pure check-digit validators: CNPJ, NF-e access key, FEBRABAN digitable line (ADR-0009)."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

_CNPJ_RE = re.compile(r"[0-9A-Z]{12}[0-9]{2}")
_CNPJ_WEIGHTS = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_FATOR_BASE = date(1997, 10, 7)
_FATOR_CYCLE_DAYS = 9000


def _mod11_cycle(digits: str) -> int:
    """Sum of digits weighted 2..9 repeating, from the rightmost digit."""
    return sum(int(d) * (2 + i % 8) for i, d in enumerate(reversed(digits)))


def _mod10(digits: str) -> int:
    total = 0
    for i, d in enumerate(reversed(digits)):
        product = int(d) * (2 if i % 2 == 0 else 1)
        total += product // 10 + product % 10
    return (10 - total % 10) % 10


def _cnpj_dv(base: str, weights: tuple[int, ...]) -> int:
    total = sum((ord(c) - 48) * w for c, w in zip(base, weights, strict=True))
    remainder = total % 11
    return 0 if remainder < 2 else 11 - remainder


def cnpj_check_digits(base: str) -> str:
    """Return the two check digits for a 12-character numeric or alphanumeric CNPJ root."""
    first = _cnpj_dv(base, _CNPJ_WEIGHTS[1:])
    second = _cnpj_dv(base + str(first), _CNPJ_WEIGHTS)
    return f"{first}{second}"


def is_valid_cnpj(value: str) -> bool:
    """Validate a numeric or alphanumeric CNPJ (IN RFB 2.229/2024); `.`, `/` and `-` are ignored."""
    cleaned = re.sub(r"[./-]", "", value)
    if not _CNPJ_RE.fullmatch(cleaned):
        return False
    return cleaned[12:] == cnpj_check_digits(cleaned[:12])


def nfe_key_check_digit(first_43: str) -> str:
    """Return the check digit for the first 43 digits of an NF-e access key."""
    remainder = _mod11_cycle(first_43) % 11
    return "0" if remainder < 2 else str(11 - remainder)


def is_valid_nfe_key(value: str) -> bool:
    """Validate a 44-digit NF-e access key by its check digit."""
    if not re.fullmatch(r"[0-9]{44}", value):
        return False
    return value[43] == nfe_key_check_digit(value[:43])


@dataclass(frozen=True)
class DigitableLine:
    """Amount and due date decoded from a valid 47-digit boleto digitable line."""

    amount: Decimal
    due_date: date | None


def _barcode(line: str) -> str:
    return line[:4] + line[32] + line[33:47] + line[4:9] + line[10:20] + line[21:31]


def digitable_line_general_dv(line: str) -> str:
    """Return the general check digit that the 47-digit line should carry at position 33."""
    remainder = _mod11_cycle(_barcode(line)[:4] + _barcode(line)[5:]) % 11
    dv = 11 - remainder
    return "1" if dv in (0, 10, 11) else str(dv)


def is_valid_digitable_line(value: str) -> bool:
    """Validate a 47-digit FEBRABAN collection boleto line: three field DVs plus the general DV."""
    line = re.sub(r"[ .]", "", value)
    if not re.fullmatch(r"[0-9]{47}", line):
        return False
    fields_ok = all(
        line[end] == str(_mod10(line[start:end])) for start, end in ((0, 9), (10, 20), (21, 31))
    )
    return fields_ok and line[32] == digitable_line_general_dv(line)


def decode_digitable_line(value: str, reference: date) -> DigitableLine:
    """Decode amount and due date of a valid line.

    The due-date factor repeats every 9000 days (1000 restarts on 2025-02-22), so the
    occurrence nearest to `reference` within the calendar is returned. Factor 0000 means no
    due date.
    """
    if not is_valid_digitable_line(value):
        raise ValueError("invalid digitable line")
    line = re.sub(r"[ .]", "", value)
    factor = int(line[33:37])
    amount = Decimal(int(line[37:47])).scaleb(-2)
    if factor == 0:
        return DigitableLine(amount, None)
    due = _FATOR_BASE + timedelta(days=factor)
    cycles = round((reference - due).days / _FATOR_CYCLE_DAYS)
    first = -((due - date.min).days // _FATOR_CYCLE_DAYS)
    last = (date.max - due).days // _FATOR_CYCLE_DAYS
    cycles = min(max(cycles, first), last)
    return DigitableLine(amount, due + timedelta(days=_FATOR_CYCLE_DAYS * cycles))
