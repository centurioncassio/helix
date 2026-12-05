"""NF-e 4.00 XML built with nfelib and validated against the official XSD (ADR-0007)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

import nfelib
from lxml import etree
from nfelib.nfe.bindings.v4_0 import leiaute_nfe_v4_00 as nfe_types
from nfelib.nfe.bindings.v4_0 import xmldsig_core_schema_v1_01 as dsig
from nfelib.nfe.bindings.v4_0.nfe_v4_00 import Nfe

from helix.generator.identity import VERTEX_CNPJ, VERTEX_NAME, Supplier
from helix.generator.olist import SupplierOrder

XSD_PATH = Path(nfelib.__file__).parent / "nfe" / "schemas" / "v4_0" / "nfe_v4.00.xsd"
SERIES = "1"

_UF_CODES = {
    "RO": "11",
    "AC": "12",
    "AM": "13",
    "RR": "14",
    "PA": "15",
    "AP": "16",
    "TO": "17",
    "MA": "21",
    "PI": "22",
    "CE": "23",
    "RN": "24",
    "PB": "25",
    "PE": "26",
    "AL": "27",
    "SE": "28",
    "BA": "29",
    "MG": "31",
    "ES": "32",
    "RJ": "33",
    "SP": "35",
    "PR": "41",
    "SC": "42",
    "RS": "43",
    "MS": "50",
    "MT": "51",
    "GO": "52",
    "DF": "53",
}
_CENT = Decimal("0.01")
_FIXED_DIGEST = b"helix-fictitious-signature"
_DUP_INTERVAL_DAYS = 30


@dataclass(frozen=True)
class NfeSpec:
    """Everything printed on one NF-e; error injection mutates a spec before rendering."""

    order: SupplierOrder
    supplier: Supplier
    number: int
    code: str
    issued_at: datetime
    order_ref: str
    order_note: str
    value_delta: Decimal = Decimal("0.00")


@dataclass(frozen=True)
class NfeResult:
    xml: str
    access_key: str
    total: Decimal
    duplicatas: tuple[tuple[str, str, Decimal], ...]


def _check_digit(first_43: str) -> str:
    """NF-e key DV (modulo 11), computed left to right: independent of the domain validator."""
    total = sum(int(d) * (2 + (42 - i) % 8) for i, d in enumerate(first_43))
    remainder = total % 11
    return "0" if remainder < 2 else str(11 - remainder)


def access_key(uf: str, issued_at: datetime, cnpj: str, number: int, code: str) -> str:
    base = f"{uf}{issued_at:%y%m}{cnpj}55{int(SERIES):03d}{number:09d}1{code}"
    return base + _check_digit(base)


def _money(value: Decimal) -> str:
    return f"{value.quantize(_CENT, rounding=ROUND_HALF_EVEN):.2f}"


def _split(total: Decimal, parts: int) -> list[Decimal]:
    share = (total / parts).quantize(_CENT, rounding=ROUND_HALF_EVEN)
    amounts = [share] * parts
    amounts[-1] = total - share * (parts - 1)
    return amounts


def _signature(key: str) -> dsig.Signature:
    return dsig.Signature(
        signedInfo=dsig.SignedInfoType(
            canonicalizationMethod=dsig.SignedInfoType.CanonicalizationMethod(),
            signatureMethod=dsig.SignedInfoType.SignatureMethod(),
            reference=dsig.ReferenceType(
                transforms=dsig.TransformsType(
                    transform=[
                        dsig.TransformType(
                            Algorithm=dsig.TtransformUri.HTTP_WWW_W3_ORG_2000_09_XMLDSIG_ENVELOPED_SIGNATURE
                        ),
                        dsig.TransformType(
                            Algorithm=dsig.TtransformUri.HTTP_WWW_W3_ORG_TR_2001_REC_XML_C14N_20010315
                        ),
                    ]
                ),
                digestMethod=dsig.ReferenceType.DigestMethod(),
                digestValue=_FIXED_DIGEST,
                URI=f"#NFe{key}",
            ),
        ),
        signatureValue=dsig.SignatureValueType(value=_FIXED_DIGEST),
        keyInfo=dsig.KeyInfoType(X509Data=dsig.X509DataType(X509Certificate=_FIXED_DIGEST)),
    )


def render_nfe(spec: NfeSpec) -> NfeResult:
    order, supplier = spec.order, spec.supplier
    uf = _UF_CODES[order.seller_state]
    key = access_key(uf, spec.issued_at, supplier.cnpj, spec.number, spec.code)
    interstate = order.seller_state != "SP"

    lines: dict[str, list[tuple[Decimal, Decimal]]] = {}
    categories: dict[str, str] = {}
    for item in order.items:
        lines.setdefault(item.product_id, []).append((item.price, item.freight))
        categories[item.product_id] = item.category
    dets: list[nfe_types.Tnfe.InfNfe.Det] = []
    total_prod = Decimal("0.00")
    total_freight = Decimal("0.00")
    for n, (product_id, rows) in enumerate(lines.items(), start=1):
        qty = len(rows)
        unit = rows[0][0]
        prod_value = sum((p for p, _ in rows), Decimal("0.00"))
        freight = sum((f for _, f in rows), Decimal("0.00"))
        if n == 1:
            freight += spec.value_delta
        total_prod += prod_value
        total_freight += freight
        dets.append(
            nfe_types.Tnfe.InfNfe.Det(
                nItem=str(n),
                prod=nfe_types.Tnfe.InfNfe.Det.Prod(
                    cProd=product_id,
                    cEAN="SEM GTIN",
                    xProd=f"PRODUTO {categories[product_id].upper()}",
                    NCM="00000000",
                    CFOP="6102" if interstate else "5102",
                    uCom="UN",
                    qCom=f"{qty}.0000",
                    vUnCom=f"{unit:.2f}",
                    vProd=_money(prod_value),
                    cEANTrib="SEM GTIN",
                    uTrib="UN",
                    qTrib=f"{qty}.0000",
                    vUnTrib=f"{unit:.2f}",
                    vFrete=_money(freight),
                    indTot=nfe_types.ProdIndTot.VALUE_1,
                    xPed=spec.order_ref,
                    nItemPed=str(n),
                ),
                imposto=nfe_types.Tnfe.InfNfe.Det.Imposto(
                    ICMS=nfe_types.Tnfe.InfNfe.Det.Imposto.Icms(
                        ICMSSN102=nfe_types.Tnfe.InfNfe.Det.Imposto.Icms.Icmssn102(
                            orig="0", CSOSN=nfe_types.Icmssn102Csosn.VALUE_102
                        )
                    ),
                    PIS=nfe_types.Tnfe.InfNfe.Det.Imposto.Pis(
                        PISNT=nfe_types.Tnfe.InfNfe.Det.Imposto.Pis.Pisnt(
                            CST=nfe_types.PisntCst.VALUE_07
                        )
                    ),
                    COFINS=nfe_types.Tnfe.InfNfe.Det.Imposto.Cofins(
                        COFINSNT=nfe_types.Tnfe.InfNfe.Det.Imposto.Cofins.Cofinsnt(
                            CST=nfe_types.CofinsntCst.VALUE_07
                        )
                    ),
                ),
            )
        )
    total = total_prod + total_freight

    due = [
        (
            f"{k:03d}",
            f"{(spec.issued_at + timedelta(days=_DUP_INTERVAL_DAYS * k)):%Y-%m-%d}",
            amount,
        )
        for k, amount in enumerate(_split(total, order.installments), start=1)
    ]
    zero = "0.00"
    inf = nfe_types.Tnfe.InfNfe(
        versao="4.00",
        Id=f"NFe{key}",
        ide=nfe_types.Tnfe.InfNfe.Ide(
            cUF=nfe_types.TcodUfIbge(uf),
            cNF=spec.code,
            natOp="VENDA DE MERCADORIA",
            mod=nfe_types.Tmod.VALUE_55,
            serie=SERIES,
            nNF=str(spec.number),
            dhEmi=f"{spec.issued_at:%Y-%m-%dT%H:%M:%S}-03:00",
            tpNF=nfe_types.IdeTpNf.VALUE_1,
            idDest=nfe_types.IdeIdDest.VALUE_2 if interstate else nfe_types.IdeIdDest.VALUE_1,
            cMunFG=f"{uf}00000",
            tpImp=nfe_types.IdeTpImp.VALUE_1,
            tpEmis=nfe_types.IdeTpEmis.VALUE_1,
            cDV=key[-1],
            tpAmb=nfe_types.Tamb.VALUE_2,
            finNFe=nfe_types.TfinNfe.VALUE_1,
            indFinal=nfe_types.IdeIndFinal.VALUE_0,
            indPres=nfe_types.IdeIndPres.VALUE_0,
            procEmi=nfe_types.TprocEmi.VALUE_0,
            verProc="helix-generator",
        ),
        emit=nfe_types.Tnfe.InfNfe.Emit(
            CNPJ=supplier.cnpj,
            xNome=supplier.name,
            enderEmit=nfe_types.TenderEmi(
                xLgr="RUA FICTICIA",
                nro="100",
                xBairro="CENTRO",
                cMun=f"{uf}00000",
                xMun="CIDADE FICTICIA",
                UF=nfe_types.TufEmi(order.seller_state),
                CEP="00000000",
            ),
            CRT=nfe_types.EmitCrt.VALUE_1,
        ),
        dest=nfe_types.Tnfe.InfNfe.Dest(
            CNPJ=VERTEX_CNPJ, xNome=VERTEX_NAME, indIEDest=nfe_types.DestIndIedest.VALUE_9
        ),
        det=dets,
        total=nfe_types.Tnfe.InfNfe.Total(
            ICMSTot=nfe_types.Tnfe.InfNfe.Total.Icmstot(
                vBC=zero,
                vICMS=zero,
                vICMSDeson=zero,
                vFCP=zero,
                vBCST=zero,
                vST=zero,
                vFCPST=zero,
                vFCPSTRet=zero,
                vProd=_money(total_prod),
                vFrete=_money(total_freight),
                vSeg=zero,
                vDesc=zero,
                vII=zero,
                vIPI=zero,
                vIPIDevol=zero,
                vPIS=zero,
                vCOFINS=zero,
                vOutro=zero,
                vNF=_money(total),
            )
        ),
        transp=nfe_types.Tnfe.InfNfe.Transp(modFrete=nfe_types.TranspModFrete.VALUE_9),
        cobr=nfe_types.Tnfe.InfNfe.Cobr(
            fat=nfe_types.Tnfe.InfNfe.Cobr.Fat(
                nFat=f"{spec.number:09d}", vOrig=_money(total), vLiq=_money(total)
            ),
            dup=[
                nfe_types.Tnfe.InfNfe.Cobr.Dup(nDup=n, dVenc=d, vDup=_money(v)) for n, d, v in due
            ],
        ),
        pag=nfe_types.Tnfe.InfNfe.Pag(
            detPag=[
                nfe_types.Tnfe.InfNfe.Pag.DetPag(
                    indPag=nfe_types.DetPagIndPag.VALUE_1, tPag="15", vPag=_money(total)
                )
            ]
        ),
        infAdic=nfe_types.Tnfe.InfNfe.InfAdic(infCpl=spec.order_note),
    )
    xml = Nfe(infNFe=inf, signature=_signature(key)).to_xml()
    return NfeResult(
        xml=xml,
        access_key=key,
        total=total,
        duplicatas=tuple((n, d, v) for n, d, v in due),
    )


_schema: etree.XMLSchema | None = None


def validate_against_xsd(xml: str) -> list[str]:
    """Errors from validating against the explicit official XSD (nfe_v4.00.xsd); [] means valid."""
    global _schema
    if _schema is None:
        _schema = etree.XMLSchema(etree.parse(str(XSD_PATH)))
    document = etree.fromstring(xml.encode())
    if _schema.validate(document):
        return []
    return [str(e) for e in _schema.error_log]
