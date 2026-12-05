from decimal import Decimal
from pathlib import Path

import pytest

from helix.generator import olist
from helix.generator.olist import SupplierOrder


def test_only_delivered_orders_grouped_by_seller(supplier_orders: list[SupplierOrder]) -> None:
    assert supplier_orders
    canceled = {f"{n + 1000:032x}" for n in range(60) if n % 10 == 0}
    assert canceled.isdisjoint(o.order_id for o in supplier_orders)
    keys = [(o.order_id, o.seller_id) for o in supplier_orders]
    assert keys == sorted(set(keys))


def test_expected_value_is_price_plus_freight(supplier_orders: list[SupplierOrder]) -> None:
    order = supplier_orders[0]
    assert order.expected_value == sum((i.price + i.freight for i in order.items), Decimal(0))
    assert isinstance(order.expected_value, Decimal)


def test_checksum_mismatch_deletes_file_and_raises(tmp_path: Path) -> None:
    target = tmp_path / "olist.zip"
    target.write_bytes(b"not the dataset")
    with pytest.raises(ValueError, match="checksum mismatch"):
        olist.download_olist(target)
    assert not target.exists()


def test_checksum_match_is_accepted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "olist.zip"
    target.write_bytes(b"dataset")
    monkeypatch.setattr(olist, "OLIST_SHA256", olist.sha256_of(target))
    assert olist.download_olist(target) == target
