"""Fictitious supplier identities: CNPJs and banks are invented and declared as such (ADR-0007)."""

import hashlib
from dataclasses import dataclass

from stdnum.br import cnpj as stdnum_cnpj  # independent of the domain validator (ADR-0007)

VERTEX_CNPJ = "99999999000191"
VERTEX_NAME = "VERTEX STORE (FICTICIO)"

FICTIONAL_BANKS: tuple[tuple[str, str], ...] = (
    ("901", "Banco Aurora (ficticio)"),
    ("902", "Banco Meridiano (ficticio)"),
    ("903", "Banco Horizonte (ficticio)"),
)


@dataclass(frozen=True)
class Supplier:
    seller_id: str
    cnpj: str
    name: str
    bank_code: str
    bank_name: str


def _digest(seed: int, seller_id: str) -> bytes:
    return hashlib.sha256(f"{seed}:{seller_id}".encode()).digest()


def supplier_for(seller_id: str, seed: int) -> Supplier:
    digest = _digest(seed, seller_id)
    root = f"{int.from_bytes(digest[:5]) % 90_000_000 + 10_000_000:08d}0001"
    cnpj = root + stdnum_cnpj.calc_check_digits(root)
    bank_code, bank_name = FICTIONAL_BANKS[digest[5] % len(FICTIONAL_BANKS)]
    return Supplier(
        seller_id=seller_id,
        cnpj=cnpj,
        name=f"FORNECEDOR {seller_id[:8].upper()} (FICTICIO)",
        bank_code=bank_code,
        bank_name=bank_name,
    )
