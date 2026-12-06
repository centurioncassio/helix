from datetime import date

import pytest

from helix.generator.boleto import due_factor


@pytest.mark.parametrize(
    ("due", "factor"),
    [
        (date(1997, 10, 7), 0),
        (date(2000, 7, 3), 1000),  # FEBRABAN published example
        (date(2025, 2, 21), 9999),  # last day of the old base
        (date(2025, 2, 22), 1000),  # new base
        (date(2025, 2, 23), 1001),
        (date(2049, 10, 13), 9999),
        (date(2049, 10, 14), 1000),  # next restart, 9000 days later
    ],
)
def test_due_factor_follows_the_2025_new_base(due: date, factor: int) -> None:
    assert due_factor(due) == factor
