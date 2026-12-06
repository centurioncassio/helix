"""CSV export of payables with formula injection neutralized (T12)."""

import csv
import io
from collections.abc import Sequence

from helix.domain.payable import Payable

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
HEADER = (
    "id",
    "nfe_id",
    "supplier_cnpj",
    "order_id",
    "installment_number",
    "due_date",
    "amount",
    "state",
    "boleto_id",
)


def neutralize(cell: str) -> str:
    """A cell Excel would read as a formula gets a leading `'` so it is shown as text."""
    return f"'{cell}" if cell.startswith(FORMULA_PREFIXES) else cell


def payables_to_csv(payables: Sequence[Payable]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(HEADER)
    for p in payables:
        cells = (
            p.id,
            p.nfe_id,
            p.supplier_cnpj,
            p.order_id,
            p.installment.number,
            p.installment.due_date.isoformat(),
            str(p.amount),
            p.state.value,
            p.boleto_id or "",
        )
        writer.writerow([neutralize(c) for c in cells])
    return out.getvalue()
