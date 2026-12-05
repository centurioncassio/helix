"""`python -m helix.adapters.db.seed`: load Olist suppliers and orders used by C01."""

import argparse
from pathlib import Path

from sqlalchemy import Engine, delete
from sqlalchemy.orm import Session

from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import OrderItemRow, OrderRow, SupplierRow
from helix.generator.batch import DEFAULT_SEED
from helix.generator.identity import supplier_for
from helix.generator.olist import DEFAULT_ZIP, SupplierOrder, download_olist, load_supplier_orders


def seed_orders(engine: Engine, orders: list[SupplierOrder], seed: int = DEFAULT_SEED) -> int:
    """Replace suppliers and orders with `orders` in one transaction; returns orders written."""
    states = {o.seller_id: o.seller_state for o in orders}
    with Session(engine) as session, session.begin():
        for table in (OrderItemRow, OrderRow, SupplierRow):
            session.execute(delete(table))
        for seller_id in sorted(states):
            s = supplier_for(seller_id, seed)
            session.add(
                SupplierRow(
                    seller_id=seller_id,
                    cnpj=s.cnpj,
                    name=s.name,
                    state=states[seller_id],
                    bank_code=s.bank_code,
                    bank_name=s.bank_name,
                )
            )
        session.flush()
        for o in orders:
            session.add(
                OrderRow(
                    order_id=o.order_id,
                    seller_id=o.seller_id,
                    purchased_at=o.purchased_at,
                    installments=o.installments,
                    expected_value=o.expected_value,
                )
            )
        session.flush()
        session.add_all(
            OrderItemRow(
                order_id=o.order_id,
                seller_id=o.seller_id,
                product_id=i.product_id,
                category=i.category,
                price=i.price,
                freight=i.freight,
            )
            for o in orders
            for i in o.items
        )
    return len(orders)


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.adapters.db.seed")
    parser.add_argument("--zip", type=Path, default=DEFAULT_ZIP)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    count = seed_orders(make_engine(), load_supplier_orders(download_olist(args.zip)), args.seed)
    print(f"{count} supplier orders loaded")


if __name__ == "__main__":
    main()
