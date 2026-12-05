"""Three-way matching invariants (I3-I6, ADR-0005, ADR-0009)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from helix.domain.money import ZERO_TOLERANCE, require_money, within_tolerance


@dataclass(frozen=True, slots=True)
class Installment:
    """A `cobr/dup` entry of an NF-e."""

    number: str
    due_date: date
    amount: Decimal

    def __post_init__(self) -> None:
        require_money(self.amount, "installment amount")


@dataclass(frozen=True, slots=True)
class BoletoData:
    beneficiary_cnpj: str
    amount: Decimal
    due_date: date

    def __post_init__(self) -> None:
        require_money(self.amount, "boleto amount")


@dataclass(frozen=True, slots=True)
class BoletoFields:
    """Checked fields of a boleto, as read by any extractor."""

    digitable_line: str
    data: BoletoData
    order_id: str
    installment_number: str


def installments_match_total(
    installments: Iterable[Installment], total: Decimal, tolerance: Decimal = ZERO_TOLERANCE
) -> bool:
    """I4: the sum of the installments equals the NF-e total."""
    return within_tolerance(sum((i.amount for i in installments), Decimal(0)), total, tolerance)


def invoice_matches_order(
    issuer_cnpj: str,
    order_supplier_cnpj: str,
    invoice_total: Decimal,
    order_expected: Decimal,
    tolerance: Decimal = ZERO_TOLERANCE,
) -> bool:
    """I3 / C01: same supplier and NF-e total equal to the order's expected value."""
    return issuer_cnpj == order_supplier_cnpj and within_tolerance(
        invoice_total, order_expected, tolerance
    )


def boleto_matches_installment(
    boleto: BoletoData,
    supplier_cnpj: str,
    installment: Installment,
    tolerance: Decimal = ZERO_TOLERANCE,
) -> bool:
    """I5 / C02: same beneficiary, amount within tolerance and same due date."""
    return (
        boleto.beneficiary_cnpj == supplier_cnpj
        and within_tolerance(boleto.amount, installment.amount, tolerance)
        and boleto.due_date == installment.due_date
    )
