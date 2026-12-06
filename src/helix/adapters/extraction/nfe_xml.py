"""Deterministic NF-e 4.00 XML reader (ADR-0008) hardened against XXE and entity bombs (T1).

The bytes are first parsed by a locked-down lxml parser that never loads a DTD, never resolves
entities and never touches the network; any document carrying a DOCTYPE is refused outright,
since NF-e never needs one. Only a DTD-free tree reaches the nfelib bindings.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from lxml import etree
from nfelib.nfe.bindings.v4_0.nfe_v4_00 import Nfe

from helix.domain.document import Finding
from helix.domain.errors import InvariantViolationError
from helix.domain.matching import Installment
from helix.domain.rules.nfe import ERROR, InvoiceFields

NFE_NS = "http://www.portalfiscal.inf.br/nfe"
MAX_XML_BYTES = 1_000_000
"""NF-e XMLs are a few dozen KB; anything above this is refused before parsing."""


class UnsafeXmlError(ValueError):
    """The XML was refused before extraction (DTD/entities, oversize, malformed, not an NF-e)."""


@dataclass(frozen=True, slots=True)
class Duplicata:
    number: str
    due_date: str
    amount: Decimal


@dataclass(frozen=True, slots=True)
class NfeFields:
    issuer_cnpj: str
    recipient_cnpj: str
    number: str
    series: str
    access_key: str
    issued_at: datetime
    total: Decimal
    items_total: Decimal
    order_reference: str | None
    duplicatas: tuple[Duplicata, ...]


def _safe_parser() -> etree.XMLParser:
    return etree.XMLParser(
        resolve_entities=False,
        load_dtd=False,
        dtd_validation=False,
        no_network=True,
        huge_tree=False,
        remove_comments=True,
        remove_pis=True,
    )


def _nfe_element(data: bytes) -> etree._Element:
    if len(data) > MAX_XML_BYTES:
        raise UnsafeXmlError(f"XML larger than {MAX_XML_BYTES} bytes")
    try:
        root = etree.fromstring(data, _safe_parser())
    except etree.XMLSyntaxError as exc:
        raise UnsafeXmlError(f"malformed XML: {exc}") from exc
    tree = root.getroottree()
    if tree.docinfo.doctype or tree.docinfo.internalDTD is not None:
        raise UnsafeXmlError("DOCTYPE/DTD is not allowed in NF-e XML")
    if root.tag == f"{{{NFE_NS}}}NFe":
        return root
    found = root.find(f"{{{NFE_NS}}}NFe")
    if root.tag == f"{{{NFE_NS}}}nfeProc" and found is not None:
        return found
    raise UnsafeXmlError(f"not an NF-e document: root {root.tag!r}")


def _dec(value: str | None) -> Decimal:
    return Decimal(value) if value else Decimal(0)


def _deducted_deson(det: Any) -> Decimal:
    """vICMSDeson of the item, only when indDeduzDeson=1 says it is deducted from the total."""
    icms = det.imposto.ICMS
    if icms is None:
        return Decimal(0)
    for group in vars(icms).values():
        flag = getattr(group, "indDeduzDeson", None)
        if flag is not None and flag.value == "1":
            return _dec(group.vICMSDeson)
    return Decimal(0)


def _items_total(inf: Any) -> Decimal:
    """Sum of item values plus header-only taxes, the composition of vNF (NF-e 4.00, W16).

    Service (ISSQN) items are not in ICMSTot.vProd: their value enters through ISSQNtot.vServ.
    """
    items = sum(
        (
            _dec(d.prod.vProd)
            + _dec(d.prod.vFrete)
            + _dec(d.prod.vSeg)
            + _dec(d.prod.vOutro)
            - _dec(d.prod.vDesc)
            - _deducted_deson(d)
            for d in inf.det
            if d.imposto is None or d.imposto.ISSQN is None
        ),
        Decimal(0),
    )
    tot = inf.total.ICMSTot
    taxes = sum(
        (_dec(v) for v in (tot.vST, tot.vFCPST, tot.vII, tot.vIPI, tot.vIPIDevol)), Decimal(0)
    )
    issqn = inf.total.ISSQNtot
    services = _dec(issqn.vServ) if issqn is not None else Decimal(0)
    return items + taxes + services


def read_nfe(data: bytes) -> NfeFields:
    """Extract the payable-relevant NF-e fields from raw XML bytes."""
    element = _nfe_element(data)
    nfe = Nfe.from_xml(etree.tostring(element, encoding="unicode"))
    inf = nfe.infNFe
    order_refs = [d.prod.xPed for d in inf.det if d.prod.xPed]
    dups = inf.cobr.dup if inf.cobr is not None else []
    return NfeFields(
        issuer_cnpj=inf.emit.CNPJ,
        recipient_cnpj=inf.dest.CNPJ,
        number=inf.ide.nNF,
        series=inf.ide.serie,
        access_key=inf.Id.removeprefix("NFe"),
        issued_at=datetime.fromisoformat(inf.ide.dhEmi),
        total=Decimal(inf.total.ICMSTot.vNF),
        items_total=_items_total(inf),
        order_reference=order_refs[0] if order_refs else None,
        duplicatas=tuple(
            Duplicata(number=d.nDup, due_date=d.dVenc, amount=Decimal(d.vDup)) for d in dups
        ),
    )


def to_invoice(fields: NfeFields) -> tuple[InvoiceFields | None, tuple[Finding, ...]]:
    """Convert extracted strings to domain types; an unparseable field becomes an R08 finding."""
    findings: list[Finding] = []
    installments: list[Installment] = []
    for dup in fields.duplicatas:
        try:
            installments.append(
                Installment(dup.number, date.fromisoformat(dup.due_date), dup.amount)
            )
        except (ValueError, InvariantViolationError) as exc:
            findings.append(Finding("R08", ERROR, f"duplicata {dup.number!r} malformed: {exc}"))
    if findings:
        return None, tuple(findings)
    return (
        InvoiceFields(
            issuer_cnpj=fields.issuer_cnpj,
            recipient_cnpj=fields.recipient_cnpj,
            number=fields.number,
            series=fields.series,
            access_key=fields.access_key,
            issued_at=fields.issued_at,
            total=fields.total,
            items_total=fields.items_total,
            order_reference=fields.order_reference,
            installments=tuple(installments),
        ),
        (),
    )
