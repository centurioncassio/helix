"""Boleto validation rules (R01, R04, R05, R08) over fields that no reader has checked (ADR-0009).

A reader checks what it reads; fields typed by a human go through the same rules here.
"""

from helix.domain.document import Finding
from helix.domain.matching import BoletoFields
from helix.domain.rules.check_digits import (
    decode_digitable_line,
    is_valid_cnpj,
    is_valid_digitable_line,
)
from helix.domain.rules.nfe import ERROR


def validate_boleto(fields: BoletoFields) -> tuple[Finding, ...]:
    """Rules that depend only on the boleto itself; an empty result means they passed."""
    data = fields.data
    findings = []
    if not is_valid_cnpj(data.beneficiary_cnpj):
        findings.append(
            Finding("R01", ERROR, f"beneficiary CNPJ {data.beneficiary_cnpj!r} is invalid")
        )
    if not is_valid_digitable_line(fields.digitable_line):
        return (*findings, Finding("R04", ERROR, "digitable line has invalid check digits"))
    # The due-date factor repeats every 9000 days: the stated due date picks the cycle.
    line = decode_digitable_line(fields.digitable_line, data.due_date)
    if line.amount != data.amount:
        findings.append(
            Finding("R05", ERROR, f"amount {data.amount} differs from the line's {line.amount}")
        )
    if line.due_date is None:
        findings.append(Finding("R08", ERROR, "digitable line carries no due date"))
    elif line.due_date != data.due_date:
        findings.append(
            Finding(
                "R05", ERROR, f"due date {data.due_date} differs from the line's {line.due_date}"
            )
        )
    return tuple(findings)
