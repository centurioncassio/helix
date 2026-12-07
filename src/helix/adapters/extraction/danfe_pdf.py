"""Native-PDF DANFE reader: text layer by code, no AI (ADR-0008, ADR-0009).

Only what the DANFE prints is read: the issue is a date without time, and the order reference is
the full one of the additional information. A field that is missing or printed with two different
values is a finding, never a guess; the rules then check the values.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from helix.adapters.extraction.boleto_pdf import pdf_text
from helix.domain.document import Finding
from helix.domain.errors import InvariantViolationError
from helix.domain.extraction import DANFE_WITHOUT_INSTALLMENTS
from helix.domain.matching import Installment
from helix.domain.rules.nfe import ERROR, InvoiceFields

_MONEY = r"\d{1,3}(?:\.\d{3})*,\d{2}"
_CNPJ = r"[0-9A-Z]{2}\.[0-9A-Z]{3}\.[0-9A-Z]{3}/[0-9A-Z]{4}-\d{2}"
_DATE = r"\d{2}/\d{2}/\d{4}"
_KEY = re.compile(r"CHAVE DE ACESSO\s+(\d{4}(?: \d{4}){10})(?!\d)")
_NUMBER = re.compile(r"Nº\s*(\d{3}\.\d{3}\.\d{3})(?!\d)")
_SERIES = re.compile(r"SÉRIE\s+(\d{1,3})(?!\d)")
_ISSUED = re.compile(rf"DATA DA EMISSÃO\s+({_DATE})")
_INSTALLMENT = re.compile(rf"(?<!\S)(\d{{3}})\s+({_DATE})\s+({_MONEY})(?!\S)")
_ORDER = re.compile(r"Pedido\s+([0-9a-f]{32})(?![0-9a-f])")
# NCM, CST/CSOSN, CFOP, unit, quantity, unit price, total, then the five tax columns.
_ITEM = re.compile(
    rf"\d{{8}} \d{{2,4}} \d{{4}} \S+ [\d.]+,\d+ [\d.]+,\d+ ({_MONEY})(?: [\d.]+,\d+){{5}}(?!\S)"
)
_TOTAL = "VALOR TOTAL DA NOTA"
_ADDED = (
    "VALOR DO FRETE",
    "VALOR DO SEGURO",
    "OUTRAS DESPESAS ACESSÓRIAS",
    "VALOR DO IPI",
    "VALOR DO ICMS ST",
)
_DISCOUNT = "DESCONTO"


@dataclass(frozen=True, slots=True)
class RawDanfe:
    """DANFE fields as read, before any rule; None (or empty) means the field was not found."""

    access_key: str | None
    issuer_cnpj: str | None
    recipient_cnpj: str | None
    number: str | None
    series: str | None
    issue_date: date | None
    total: Decimal | None
    items_total: Decimal | None
    order_reference: str | None
    installments: tuple[tuple[str, date, Decimal], ...]


def check_danfe(raw: RawDanfe) -> tuple[InvoiceFields | None, tuple[Finding, ...]]:
    """Typed fields for the rules, whatever the extractor; a missing field is an R08 finding.

    Installments are required here: a DANFE read without them would be reconciled with no
    payable and would then block the XML of the same NF-e as a duplicate (C03).
    """
    findings: list[Finding] = []
    installments: list[Installment] = []
    for number, due, amount in raw.installments:
        try:
            installments.append(Installment(number, due, amount))
        except InvariantViolationError as exc:
            findings.append(Finding("R08", ERROR, f"duplicata {number!r} malformed: {exc}"))
    if not raw.installments:
        findings.append(Finding("R08", ERROR, DANFE_WITHOUT_INSTALLMENTS))
    required = {
        "access_key": raw.access_key,
        "issuer_cnpj": raw.issuer_cnpj,
        "recipient_cnpj": raw.recipient_cnpj,
        "number": raw.number,
        "series": raw.series,
        "issue_date": raw.issue_date,
        "total": raw.total,
        "items_total": raw.items_total,
        "order_reference": raw.order_reference,
    }
    findings += [
        Finding("R08", ERROR, f"{name} missing in the DANFE")
        for name, value in required.items()
        if value is None
    ]
    if (
        findings
        or raw.access_key is None
        or raw.issuer_cnpj is None
        or raw.recipient_cnpj is None
        or raw.number is None
        or raw.series is None
        or raw.issue_date is None
        or raw.total is None
        or raw.items_total is None
    ):
        return None, tuple(findings)
    return (
        InvoiceFields(
            issuer_cnpj=raw.issuer_cnpj,
            recipient_cnpj=raw.recipient_cnpj,
            number=raw.number,
            series=raw.series,
            access_key=raw.access_key,
            issued_at=raw.issue_date,
            total=raw.total,
            items_total=raw.items_total,
            order_reference=raw.order_reference,
            installments=tuple(installments),
        ),
        (),
    )


def _only(values: list[str]) -> str | None:
    """The value when it is unique; none or two different ones = not read."""
    return values[0] if len(set(values)) == 1 else None


def _between(text: str, start: str, end: str) -> str:
    """Text of a DANFE block, or empty when the block is not there."""
    _, found, rest = text.partition(start)
    block, closed, _ = rest.partition(end)
    return block if found and closed else ""


def _money(text: str) -> Decimal:
    return Decimal(text.replace(".", "").replace(",", "."))


def _date(text: str) -> date | None:
    day, month, year = text.split("/")
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def _labelled(block: str, label: str) -> Decimal | None:
    value = _only(re.findall(rf"^{label}\s+({_MONEY})(?!\S)", block, re.MULTILINE))
    return None if value is None else _money(value)


def _items_total(taxes: str, products: str) -> Decimal | None:
    """Sum of the item lines plus what the header adds to them (the composition of vNF)."""
    items = [_money(v) for v in _ITEM.findall(products)]
    added = [_labelled(taxes, label) for label in _ADDED]
    discount = _labelled(taxes, _DISCOUNT)
    known = [v for v in added if v is not None]
    if not items or discount is None or len(known) != len(added):
        return None
    return sum(items, Decimal(0)) + sum(known, Decimal(0)) - discount


def _raw(text: str) -> RawDanfe:
    issuer = _between(text, "INSCRIÇÃO ESTADUAL DO SUBST. TRIB", "DESTINATÁRIO / REMETENTE")
    recipient = _between(text, "DESTINATÁRIO / REMETENTE", "DATA DA EMISSÃO")
    bills = _between(text, "FATURA / DUPLICATAS", "CÁLCULO DO IMPOSTO")
    taxes = _between(text, "CÁLCULO DO IMPOSTO", "TRANSPORTADOR / VOLUMES TRANSPORTADOS")
    _, _, products = text.partition("DADOS DO PRODUTO / SERVIÇO")
    key = _only(_KEY.findall(text))
    issuer_cnpj = _only(re.findall(_CNPJ, issuer))
    recipient_cnpj = _only(re.findall(_CNPJ, recipient))
    number = _only(_NUMBER.findall(text))
    issued = _only(_ISSUED.findall(text))
    rows = [(n, _date(due), _money(amount)) for n, due, amount in _INSTALLMENT.findall(bills)]
    dated = tuple((n, due, amount) for n, due, amount in rows if due is not None)
    return RawDanfe(
        access_key=key.replace(" ", "") if key else None,
        issuer_cnpj=re.sub(r"[./-]", "", issuer_cnpj) if issuer_cnpj else None,
        recipient_cnpj=re.sub(r"[./-]", "", recipient_cnpj) if recipient_cnpj else None,
        number=str(int(number.replace(".", ""))) if number else None,
        series=_only(_SERIES.findall(text)),
        issue_date=_date(issued) if issued else None,
        total=_labelled(taxes, _TOTAL),
        items_total=_items_total(taxes, products),
        order_reference=_only(_ORDER.findall(text)),
        installments=dated if len(dated) == len(rows) else (),
    )


def read_danfe(data: bytes) -> tuple[InvoiceFields | None, tuple[Finding, ...]]:
    """Extract the NF-e fields from the DANFE text; any missing field is a finding."""
    return check_danfe(_raw(pdf_text(data)))
