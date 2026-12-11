"""NF-e validation (R01-R03, R06-R08) and order reconciliation (C01, C03) rules (ADR-0009).

Every rule is a pure function returning findings; an empty result means the rule passed.
"""

from collections import Counter
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from helix.domain.document import Finding
from helix.domain.matching import Installment, installments_match_total
from helix.domain.money import ZERO_TOLERANCE, within_tolerance
from helix.domain.rules.check_digits import is_valid_cnpj, is_valid_nfe_key

ERROR = "error"
ORDER_TZ = ZoneInfo("America/Sao_Paulo")
"""Olist purchase timestamps are naive local time in Brazil."""

type IssueMoment = datetime | date
"""When the NF-e was issued: date and time (XML) or a plain `date` (DANFE prints no time)."""


def issue_day(issued: IssueMoment) -> date:
    return issued.date() if isinstance(issued, datetime) else issued


@dataclass(frozen=True, slots=True)
class InvoiceFields:
    """NF-e fields after the boundary conversion (dates parsed, money as Decimal)."""

    issuer_cnpj: str
    recipient_cnpj: str
    number: str
    series: str
    access_key: str
    issued_at: IssueMoment
    total: Decimal
    items_total: Decimal
    order_reference: str | None
    installments: tuple[Installment, ...]


@dataclass(frozen=True, slots=True)
class Order:
    """A purchase order the NF-e must match (C01)."""

    order_id: str
    supplier_cnpj: str
    purchased_at: datetime
    expected_value: Decimal


def _finding(code: str, reason: str) -> Finding:
    return Finding(code, ERROR, reason)


def check_cnpjs(fields: InvoiceFields) -> tuple[Finding, ...]:
    """R01: issuer and recipient CNPJ check digits."""
    return tuple(
        _finding("R01", f"CNPJ {name} {value!r} com dígitos verificadores inválidos")
        for name, value in (
            ("do emitente", fields.issuer_cnpj),
            ("do destinatário", fields.recipient_cnpj),
        )
        if not is_valid_cnpj(value)
    )


def check_access_key(fields: InvoiceFields) -> tuple[Finding, ...]:
    """R02: 44 digits with a valid check digit."""
    if is_valid_nfe_key(fields.access_key):
        return ()
    return (_finding("R02", f"chave de acesso {fields.access_key!r} inválida"),)


def check_key_fields(fields: InvoiceFields) -> tuple[Finding, ...]:
    """R03: extracted fields equal the ones encoded in the access key."""
    key = fields.access_key
    if len(key) != 44:
        return ()  # R02 already reports a malformed key
    encoded = {
        "data de emissão (AAMM)": (key[2:6], f"{fields.issued_at:%y%m}"),
        "CNPJ do emitente": (key[6:20], fields.issuer_cnpj),
        "série": (key[22:25], fields.series.zfill(3)),
        "número": (key[25:34], fields.number.zfill(9)),
    }
    return tuple(
        _finding("R03", f"{name} {extracted!r} difere da chave de acesso, {in_key!r}")
        for name, (in_key, extracted) in encoded.items()
        if in_key != extracted
    )


def check_installments_total(
    fields: InvoiceFields, tolerance: Decimal = ZERO_TOLERANCE
) -> tuple[Finding, ...]:
    """R06: the sum of the items equals the NF-e total; so does the sum of installments (I4)."""
    findings = []
    if abs(fields.items_total - fields.total) > tolerance:
        findings.append(
            _finding("R06", f"soma dos itens {fields.items_total} difere do total {fields.total}")
        )
    if fields.installments and not installments_match_total(
        fields.installments, fields.total, tolerance
    ):
        findings.append(_finding("R06", "soma das duplicatas difere do total da NF-e (I4)"))
    return tuple(findings)


def check_due_dates(fields: InvoiceFields) -> tuple[Finding, ...]:
    """R07: every due date is on or after the issue date."""
    issued = issue_day(fields.issued_at)
    return tuple(
        _finding("R07", f"duplicata {i.number} vence em {i.due_date}, antes da emissão em {issued}")
        for i in fields.installments
        if i.due_date < issued
    )


def check_issue_after_purchase(fields: InvoiceFields, order: Order) -> tuple[Finding, ...]:
    """R07: the NF-e is issued on or after the order purchase.

    With date and time the instants are compared; with the date only, the days in Sao Paulo.
    """
    purchased = order.purchased_at
    if purchased.tzinfo is None:
        purchased = purchased.replace(tzinfo=ORDER_TZ)
    issued = fields.issued_at
    if isinstance(issued, datetime):
        if issued.tzinfo is None:
            issued = issued.replace(tzinfo=ORDER_TZ)
        in_order = issued >= purchased
    else:
        in_order = issued >= purchased.astimezone(ORDER_TZ).date()
    if in_order:
        return ()
    return (
        _finding(
            "R07",
            f"emitida em {fields.issued_at:%Y-%m-%d}, "
            f"antes da compra em {order.purchased_at:%Y-%m-%d}",
        ),
    )


def check_required(fields: InvoiceFields) -> tuple[Finding, ...]:
    """R08: mandatory fields present and in schema format."""
    problems = []
    if not fields.number.isdigit():
        problems.append("number")
    if not fields.series.isdigit():
        problems.append("series")
    if not fields.order_reference:
        problems.append("order_reference")
    return tuple(_finding("R08", f"{name} ausente ou em formato inválido") for name in problems)


def check_installment_numbers(fields: InvoiceFields) -> tuple[Finding, ...]:
    """R08: every installment has a number, once per NF-e, because it identifies the payable.

    Compared exactly as the payable stores it: "1" and "001" are two different payables.
    """
    missing = tuple(
        _finding("R08", f"duplicata {position} sem número")
        for position, i in enumerate(fields.installments, start=1)
        if not i.number.strip()
    )
    return missing + tuple(
        _finding("R08", f"número de duplicata {number!r} repetido {times} vezes na NF-e")
        for number, times in Counter(i.number for i in fields.installments).items()
        if times > 1 and number.strip()
    )


def validate_invoice(
    fields: InvoiceFields, tolerance: Decimal = ZERO_TOLERANCE
) -> tuple[Finding, ...]:
    """Validation rules that depend only on the NF-e itself."""
    return (
        check_required(fields)
        + check_installment_numbers(fields)
        + check_cnpjs(fields)
        + check_access_key(fields)
        + check_key_fields(fields)
        + check_installments_total(fields, tolerance)
        + check_due_dates(fields)
    )


def check_duplicate(
    fields: InvoiceFields, registered_keys: AbstractSet[str]
) -> tuple[Finding, ...]:
    """C03: the access key is already registered."""
    if fields.access_key in registered_keys:
        return (_finding("C03", f"chave de acesso {fields.access_key} já registrada"),)
    return ()


def check_order(
    fields: InvoiceFields, order: Order | None, tolerance: Decimal = ZERO_TOLERANCE
) -> tuple[Finding, ...]:
    """C01: order exists, its supplier is the issuer and the total equals the expected value."""
    if order is None:
        return (_finding("C01", f"pedido {fields.order_reference!r} não encontrado"),)
    findings = []
    if order.supplier_cnpj != fields.issuer_cnpj:
        findings.append(_finding("C01", "emitente difere do fornecedor do pedido"))
    if not within_tolerance(fields.total, order.expected_value, tolerance):
        findings.append(
            _finding(
                "C01",
                f"total {fields.total} difere do valor esperado do pedido, {order.expected_value}",
            )
        )
    return tuple(findings)


def reconcile_invoice(
    fields: InvoiceFields,
    order: Order | None,
    registered_keys: AbstractSet[str],
    tolerance: Decimal = ZERO_TOLERANCE,
) -> tuple[Finding, ...]:
    """Reconciliation against the order and the registered NF-e (C01, C03, R07 purchase date)."""
    findings = check_duplicate(fields, registered_keys) + check_order(fields, order, tolerance)
    if order is not None:
        findings += check_issue_after_purchase(fields, order)
    return findings
