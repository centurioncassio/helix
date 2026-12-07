"""#21: the eval gate fails below the baseline and on any hard target."""

from helix.eval.__main__ import gate
from helix.eval.run import Report

BASELINE = {
    "accuracy": {"boleto_escaneado.amount": 0.8},
    "detection": {"C01.recall": 1.0},
    "automation": {"nativo": 0.7},
    "counts": {"injection.total": 2},
}


def _report(**changes: object) -> Report:
    report = Report(
        accuracy={"boleto_escaneado.amount": 0.8},
        detection={"C01.recall": 1.0},
        automation={"nativo": 0.7},
        seconds={"nfe_xml.p95": 0.05},
        counts={"injection.total": 2, "injection.no_effect": 2, "wrong_approved.nfe_xml": 0},
    )
    for name, value in changes.items():
        group, key = name.split("__")
        getattr(report, group)[key.replace("_dot_", ".")] = value
    return report


def test_at_baseline_passes() -> None:
    assert gate(_report(), BASELINE) == []


def test_accuracy_below_baseline_fails() -> None:
    assert gate(_report(accuracy__boleto_escaneado_dot_amount=0.79), BASELINE)


def test_missing_metric_counts_as_zero_and_fails() -> None:
    report = _report()
    del report.detection["C01.recall"]
    assert gate(report, BASELINE)


def test_any_wrong_field_approved_fails() -> None:
    assert gate(_report(counts__wrong_approved_dot_nfe_xml=1), BASELINE)


def test_injection_with_effect_or_fewer_cases_fails() -> None:
    assert gate(_report(counts__injection_dot_no_effect=1), BASELINE)
    assert gate(_report(counts__injection_dot_total=1, counts__injection_dot_no_effect=1), BASELINE)


def test_danfe_injection_is_gated_like_the_boleto_one() -> None:
    baseline = {**BASELINE, "counts": {"injection.total": 2, "injection_danfe.total": 1}}
    total, safe = "counts__injection_danfe_dot_total", "counts__injection_danfe_dot_no_effect"
    assert gate(_report(**{total: 1, safe: 1}), baseline) == []
    assert gate(_report(**{total: 1, safe: 0}), baseline)
    assert gate(_report(), baseline)


def test_xml_p95_above_one_second_fails() -> None:
    assert gate(_report(seconds__nfe_xml_dot_p95=1.2), BASELINE)
