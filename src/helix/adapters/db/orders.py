"""Order reads for C01: each Olist order with its supplier's CNPJ."""

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from helix.adapters.db.models import OrderRow, SupplierRow
from helix.domain.rules.nfe import Order


def load_orders(engine: Engine) -> list[Order]:
    stmt = select(OrderRow, SupplierRow.cnpj).join(
        SupplierRow, SupplierRow.seller_id == OrderRow.seller_id
    )
    with Session(engine) as session:
        return [
            Order(
                order_id=o.order_id,
                supplier_cnpj=cnpj,
                purchased_at=o.purchased_at,
                expected_value=o.expected_value,
            )
            for o, cnpj in session.execute(stmt)
        ]
