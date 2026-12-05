import zipfile
from pathlib import Path

import pytest

from helix.generator.olist import SupplierOrder, load_supplier_orders

_STATES = ("SP", "RJ", "MG", "BA")


def _csv(header: str, rows: list[str]) -> str:
    return "\n".join([header, *rows]) + "\n"


@pytest.fixture(scope="session")
def olist_zip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    orders, items, payments, sellers, products = [], [], [], [], []
    for s in range(4):
        sellers.append(f"{s:032x},13023,cidade,{_STATES[s]}")
    for p in range(6):
        products.append(f"{p + 100:032x},cat_{p},1,1,1,1,1,1,1,1")
    for n in range(60):
        oid = f"{n + 1000:032x}"
        status = "delivered" if n % 10 else "canceled"
        orders.append(f"{oid},c{n},{status},2018-03-{n % 28 + 1:02d} 10:00:00,,,,")
        payments.append(f"{oid},1,credit_card,{n % 4 + 1},10.00")
        for k in range(n % 3 + 1):
            seller = f"{(n + k) % 4:032x}"
            product = f"{(n + k) % 6 + 100:032x}"
            items.append(
                f"{oid},{k + 1},{product},{seller},2018-04-01 00:00:00,{20 + n}.90,{k + 5}.33"
            )
    path = tmp_path_factory.mktemp("olist") / "olist.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "olist_orders_dataset.csv",
            _csv("order_id,customer_id,order_status,order_purchase_timestamp,a,b,c,d", orders),
        )
        z.writestr(
            "olist_order_items_dataset.csv",
            _csv(
                "order_id,order_item_id,product_id,seller_id,shipping_limit_date,price,freight_value",
                items,
            ),
        )
        z.writestr(
            "olist_order_payments_dataset.csv",
            _csv(
                "order_id,payment_sequential,payment_type,payment_installments,payment_value",
                payments,
            ),
        )
        z.writestr(
            "olist_sellers_dataset.csv",
            _csv("seller_id,seller_zip_code_prefix,seller_city,seller_state", sellers),
        )
        z.writestr(
            "olist_products_dataset.csv",
            _csv(
                "product_id,product_category_name,a,b,c,d,e,f,g,h",
                products,
            ),
        )
    return path


@pytest.fixture(scope="session")
def supplier_orders(olist_zip: Path) -> list[SupplierOrder]:
    return load_supplier_orders(olist_zip)
