"""Olist public dataset: scripted download with checksum, and supplier orders (docs/domain.md)."""

import csv
import hashlib
import io
import shutil
import urllib.request
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

OLIST_URL = "https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce"
OLIST_SHA256 = "967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784"
OLIST_LICENSE = "CC BY-NC-SA 4.0"
DEFAULT_ZIP = Path("data/raw/olist.zip")

_PURCHASE_FORMAT = "%Y-%m-%d %H:%M:%S"


@dataclass(frozen=True)
class OrderItem:
    product_id: str
    category: str
    price: Decimal
    freight: Decimal


@dataclass(frozen=True)
class SupplierOrder:
    """One Olist order as fulfilled by one seller (the supplier)."""

    order_id: str
    seller_id: str
    seller_state: str
    purchased_at: datetime
    installments: int
    items: tuple[OrderItem, ...]

    @property
    def expected_value(self) -> Decimal:
        return sum((i.price + i.freight for i in self.items), Decimal("0.00"))


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_olist(target: Path = DEFAULT_ZIP) -> Path:
    """Download the dataset once and verify its SHA-256; a mismatch deletes the file and raises."""
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        # Kaggle answers 404 to urllib's default User-Agent.
        request = urllib.request.Request(OLIST_URL, headers={"User-Agent": "helix"})
        with urllib.request.urlopen(request) as response, target.open("wb") as out:  # noqa: S310 - fixed https URL
            shutil.copyfileobj(response, out)
    actual = sha256_of(target)
    if actual != OLIST_SHA256:
        target.unlink()
        raise ValueError(f"olist checksum mismatch: expected {OLIST_SHA256}, got {actual}")
    return target


def _rows(archive: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    with archive.open(name) as raw:
        return list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8")))


def load_supplier_orders(zip_path: Path) -> list[SupplierOrder]:
    """Delivered orders, one entry per (order, seller), sorted by (order_id, seller_id)."""
    with zipfile.ZipFile(zip_path) as archive:
        orders = {
            r["order_id"]: r
            for r in _rows(archive, "olist_orders_dataset.csv")
            if r["order_status"] == "delivered"
        }
        sellers = {
            r["seller_id"]: r["seller_state"] for r in _rows(archive, "olist_sellers_dataset.csv")
        }
        categories = {
            r["product_id"]: r["product_category_name"]
            for r in _rows(archive, "olist_products_dataset.csv")
        }
        payments: dict[str, int] = {}
        for r in _rows(archive, "olist_order_payments_dataset.csv"):
            if r["payment_sequential"] == "1":
                payments[r["order_id"]] = int(r["payment_installments"])
        grouped: dict[tuple[str, str], list[OrderItem]] = defaultdict(list)
        for r in _rows(archive, "olist_order_items_dataset.csv"):
            if r["order_id"] in orders:
                grouped[(r["order_id"], r["seller_id"])].append(
                    OrderItem(
                        product_id=r["product_id"],
                        category=categories.get(r["product_id"]) or "sem_categoria",
                        price=Decimal(r["price"]),
                        freight=Decimal(r["freight_value"]),
                    )
                )
    return [
        SupplierOrder(
            order_id=order_id,
            seller_id=seller_id,
            seller_state=sellers[seller_id],
            purchased_at=datetime.strptime(  # Olist timestamps are naive
                orders[order_id]["order_purchase_timestamp"], _PURCHASE_FORMAT
            ),
            installments=max(1, payments.get(order_id, 1)),
            items=tuple(items),
        )
        for (order_id, seller_id), items in sorted(grouped.items())
    ]
