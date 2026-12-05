from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from helix.domain.rules.check_digits import (
    _mod10,
    _mod11_cycle,
    cnpj_check_digits,
    decode_digitable_line,
    digitable_line_general_dv,
    is_valid_cnpj,
    is_valid_digitable_line,
    is_valid_nfe_key,
    nfe_key_check_digit,
)

# External examples: Receita Federal (CNPJ alphanumeric, IN RFB 2.229/2024), hubdodesenvolvedor
# (NF-e key), boletobancario-codigodebarras.com (Banco do Brasil digitable line).
CNPJ_OFFICIAL_ALPHA = "12.ABC.345/01DE-35"
CNPJ_NUMERIC = "11.222.333/0001-81"
NFE_KEY = "35260911222333000181550010000123451482130755"
LINE = "00190.50095 40144.816069 06809.350314 3 37370000000100"

CNPJ_BASE = st.text(alphabet="0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=12, max_size=12)
DIGITS43 = st.text(alphabet="0123456789", min_size=43, max_size=43)


def _other_digit(char: str, delta: int) -> str:
    return str((int(char) + delta) % 10)


def _flip_cnpj_char(value: str, pos: int, delta: int) -> str:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    chars = alphabet if pos < 12 else alphabet[:10]
    new = chars[(chars.index(value[pos]) + delta) % len(chars)]
    return value[:pos] + new + value[pos + 1 :]


@pytest.mark.parametrize(
    "value", [CNPJ_OFFICIAL_ALPHA, "12ABC34501DE35", CNPJ_NUMERIC, "11444777000161"]
)
def test_cnpj_valid(value: str) -> None:
    assert is_valid_cnpj(value)


@pytest.mark.parametrize(
    "value",
    [
        "11.222.333/0001-82",
        "12.ABC.345/01DE-36",
        "1122233300018",
        "12.abc.345/01DE-35",
        "",
        "12.ABC.345/01DE-3A",
    ],
)
def test_cnpj_invalid(value: str) -> None:
    assert not is_valid_cnpj(value)


@given(CNPJ_BASE)
def test_cnpj_generated_dv_validates(base: str) -> None:
    assert is_valid_cnpj(base + cnpj_check_digits(base))


@given(CNPJ_BASE, st.integers(0, 13), st.integers(1, 35))
def test_cnpj_one_char_changed_fails(base: str, pos: int, delta: int) -> None:
    # Spec limit: ASCII-48 values 11 apart (e.g. "6" and "A") weigh the same modulo 11.
    value = base + cnpj_check_digits(base)
    changed = _flip_cnpj_char(value, pos, delta)
    same_weight = (ord(changed[pos]) - ord(value[pos])) % 11 == 0
    assert same_weight or not is_valid_cnpj(changed)


def test_nfe_key_valid() -> None:
    assert is_valid_nfe_key(NFE_KEY)
    assert is_valid_nfe_key("35260611222333000181550010000000011000000001")


@pytest.mark.parametrize("value", [NFE_KEY[:43] + "4", NFE_KEY[:43], NFE_KEY + "0", "A" * 44, ""])
def test_nfe_key_invalid(value: str) -> None:
    assert not is_valid_nfe_key(value)


@given(DIGITS43)
def test_nfe_key_generated_dv_validates(first_43: str) -> None:
    assert is_valid_nfe_key(first_43 + nfe_key_check_digit(first_43))


@given(DIGITS43, st.integers(0, 43), st.integers(1, 9))
def test_nfe_key_one_digit_changed_fails(first_43: str, pos: int, delta: int) -> None:
    # Spec limit: remainders 0 and 1 both yield DV 0, so a change moving between them goes unseen.
    key = first_43 + nfe_key_check_digit(first_43)
    changed = key[:pos] + _other_digit(key[pos], delta) + key[pos + 1 :]
    both_collapse = (
        pos < 43 and _mod11_cycle(first_43) % 11 < 2 and _mod11_cycle(changed[:43]) % 11 < 2
    )
    assert both_collapse or not is_valid_nfe_key(changed)


def test_line_valid_and_decoded() -> None:
    assert is_valid_digitable_line(LINE)
    assert is_valid_digitable_line(LINE.replace(" ", "").replace(".", ""))
    decoded = decode_digitable_line(LINE, reference=date(2007, 10, 1))
    assert decoded.amount == Decimal("1.00")
    assert decoded.due_date == date(2007, 12, 31)


def test_line_due_date_cycle_follows_reference() -> None:
    assert decode_digitable_line(LINE, reference=date(2026, 12, 5)).due_date == date(
        2007, 12, 31
    ) + timedelta(days=9000)


def test_line_zero_factor_has_no_due_date() -> None:
    body = LINE.replace(" ", "").replace(".", "")
    zero = body[:33] + "0000" + body[37:]
    # recompute general DV and field DVs are unchanged (factor is not in fields 1-3 DVs)
    fixed = zero[:32] + digitable_line_general_dv(zero) + zero[33:]
    assert decode_digitable_line(fixed, reference=date(2026, 1, 1)).due_date is None


@pytest.mark.parametrize(
    "value",
    [LINE[:-1] + "1", LINE.replace("00190", "00191", 1), LINE.replace(" 3 ", " 4 "), "123", ""],
)
def test_line_invalid(value: str) -> None:
    assert not is_valid_digitable_line(value)
    with pytest.raises(ValueError, match="invalid digitable line"):
        decode_digitable_line(value, reference=date(2026, 1, 1))


@given(st.integers(0, 9999), st.integers(0, 10**10 - 1), st.integers(0, 999))
def test_line_generated_dvs_validate_and_roundtrip(factor: int, cents: int, bank: int) -> None:
    body = f"{bank:03d}900001", "0123456789", "9876543210"
    fields = [b + str(_mod10(b)) for b in body]
    tail = f"{factor:04d}{cents:010d}"
    draft = fields[0] + fields[1] + fields[2] + "0" + tail
    line = draft[:32] + digitable_line_general_dv(draft) + draft[33:]
    assert is_valid_digitable_line(line)
    assert decode_digitable_line(line, date(2026, 1, 1)).amount == Decimal(cents).scaleb(-2)


@given(st.integers(0, 46), st.integers(1, 9))
def test_line_one_digit_changed_fails(pos: int, delta: int) -> None:
    body = LINE.replace(" ", "").replace(".", "")
    changed = body[:pos] + _other_digit(body[pos], delta) + body[pos + 1 :]
    assert not is_valid_digitable_line(changed)
