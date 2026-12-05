from datetime import UTC, date, datetime
from decimal import Decimal

from helix.domain.audit import Role, User
from helix.domain.document import Document, DocumentFormat, DocumentKind, DocumentState
from helix.domain.matching import BoletoData, Installment

AT = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
HASH_A = "a" * 64
HASH_B = "b" * 64
SUPPLIER = "11222333000181"
ANALYST = User("u-analyst", "Ana", Role.ANALYST)
MANAGER = User("u-manager", "Gil", Role.MANAGER)
INSTALLMENT = Installment("001", date(2027, 1, 10), Decimal("100.00"))
BOLETO_DATA = BoletoData(SUPPLIER, Decimal("100.00"), date(2027, 1, 10))


def doc(
    state: DocumentState = DocumentState.RECEIVED,
    kind: DocumentKind = DocumentKind.NFE,
    id: str = "d1",
    corrected_by: frozenset[str] = frozenset(),
) -> Document:
    return Document(
        id=id,
        kind=kind,
        format=DocumentFormat.XML,
        content_hash=HASH_A,
        state=state,
        corrected_by=corrected_by,
    )
