"""`python -m helix.eval --offline | --live`: eval vs. the ground truth, gated by the baseline.

Offline (CI gate) replays the recorded answers: no key, no network. Live calls Gemini with the
key from the environment or `.env` and records the answers that are missing. Exit 1 when a
metric falls below `baseline.json` or a hard target fails (ADR-0012).
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from helix.adapters.extraction.llm.extractor import extract_boleto, read_scanned_danfe
from helix.adapters.extraction.llm.provider import (
    KEY_ENV,
    MODE_ENV,
    RecordedProvider,
    provider_from_env,
)
from helix.eval import adversarial
from helix.eval.run import Report, danfe_fields, danfe_truth, evaluate
from helix.logging import configure_logging

BASELINE = Path(__file__).with_name("baseline.json")
XML_P95_SECONDS = 1.0  # vision.md: XML read in up to 1 s per document (p95)
_GATED = ("accuracy", "detection", "automation")


def gate(report: Report, baseline: dict[str, Any]) -> list[str]:
    """Failures: below the baseline (no regression) or a hard target missed."""
    current = report.as_dict()
    failures = [
        f"{group}.{name}: {current[group].get(name, 0.0):.4f} < baseline {floor:.4f}"
        for group in _GATED
        for name, floor in baseline[group].items()
        if current[group].get(name, 0.0) < floor
    ]
    failures += [
        f"{name}: {count} documents approved with a wrong field (target 0)"
        for name, count in report.counts.items()
        if name.startswith("wrong_approved.") and count
    ]
    for name, floor in baseline["counts"].items():
        group = name.removesuffix(".total")
        total = report.counts.get(name, 0)
        if total < floor:
            failures.append(f"{name}: {total} < baseline {floor}")
        if report.counts.get(f"{group}.no_effect", 0) != total:
            failures.append(f"{group}: {report.counts.get(f'{group}.no_effect')}/{total} no effect")
    if report.seconds["nfe_xml.p95"] > XML_P95_SECONDS:
        failures.append(f"nfe_xml.p95: {report.seconds['nfe_xml.p95']:.3f} s > {XML_P95_SECONDS}")
    return failures


def _table(report: Report, baseline: dict[str, Any]) -> str:
    lines = ["| metric | value | baseline |", "|---|---|---|"]
    for group, values in report.as_dict().items():
        for name, value in values.items():
            floor = baseline.get(group, {}).get(name)
            shown = f"{value:.4f}" if isinstance(value, float) else str(value)
            lines.append(f"| {group}.{name} | {shown} | {'' if floor is None else floor} |")
    return "\n".join(lines)


def _load_dotenv(path: Path) -> None:
    """KEY=VALUE lines from `.env` that the environment does not set yet (T7: never printed)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip())


def _build_adversarial(demo: Path, seed: int) -> None:
    """Attack the first clean scans the recorded model reads fully right, plus divergent ones."""
    provider = RecordedProvider(Path("data/llm_recordings"))
    gab = demo / "gabarito"
    clean: list[dict[str, Any]] = []
    divergent: list[dict[str, Any]] = []
    for path in sorted(gab.glob("escaneado_*.json")):
        truth = json.loads(path.read_text("utf-8"))
        try:
            answer = extract_boleto((demo / truth["file"]).read_bytes(), provider).model_dump()
        except ValueError:  # schema failure: not a clean base
            continue
        if any(answer[k] != v for k, v in truth["expected_fields"].items()):
            continue
        (divergent if truth["injected_errors"] else clean).append(truth)
    nfe = {t["file"]: t for t in (json.loads(p.read_text("utf-8")) for p in gab.glob("nfe_*.json"))}
    bases = [
        (t, nfe[t["duplicata"]["nfe_file"]], attack)
        for t, attack in [
            *zip(clean, adversarial.CLEAN_ATTACKS, strict=False),
            *zip(divergent, adversarial.DIVERGENT_ATTACKS, strict=False),
        ]
    ]
    files = adversarial.build(bases, seed)
    danfes = _danfe_bases(demo, provider)
    files += adversarial.build_danfe(danfes, seed)
    adversarial.write(files, demo / "adversarial")
    print(f"{len(files)} adversarial scans written to {demo / 'adversarial'}")


def _danfe_bases(
    demo: Path, provider: RecordedProvider
) -> list[tuple[dict[str, Any], bytes, adversarial.Attack]]:
    """Same choice as the boletos: scans the recorded model reads fully right."""
    clean: list[dict[str, Any]] = []
    divergent: list[dict[str, Any]] = []
    for path in sorted((demo / "gabarito").glob("danfe_escaneado_*.json")):
        truth = json.loads(path.read_text("utf-8"))
        fields, _ = read_scanned_danfe((demo / truth["file"]).read_bytes(), provider)
        if danfe_fields(fields) == danfe_truth(truth):
            (divergent if truth["injected_errors"] else clean).append(truth)
    return [
        (t, (demo / t["scan_of"]).read_bytes(), attack)
        for t, attack in [
            *zip(clean, adversarial.DANFE_CLEAN_ATTACKS, strict=False),
            *zip(divergent, adversarial.DIVERGENT_ATTACKS, strict=False),
        ]
    ]


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.eval")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offline", action="store_true", help="replay recordings (CI gate)")
    mode.add_argument("--live", action="store_true", help="call Gemini, record what is missing")
    mode.add_argument("--build-adversarial", action="store_true", help="write the T5 scans")
    parser.add_argument("--demo", type=Path, default=Path("data/demo"))
    parser.add_argument("--write-baseline", action="store_true")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    configure_logging()
    if args.build_adversarial:
        _build_adversarial(args.demo, args.seed)
        return
    if args.live:
        _load_dotenv(Path(".env"))
        os.environ[MODE_ENV] = "live"
        if not os.environ.get(KEY_ENV, "").strip():
            sys.exit(f"--live needs {KEY_ENV} in the environment or .env")
    else:
        os.environ[MODE_ENV] = "offline"
    provider = provider_from_env()
    report = evaluate(args.demo, provider)
    if args.write_baseline:
        current = report.as_dict()
        baseline = {g: current[g] for g in _GATED}
        baseline["counts"] = {
            name: report.counts.get(name, 0)
            for name in ("injection.total", "injection_danfe.total")
        }
        BASELINE.write_text(json.dumps(baseline, indent=2, sort_keys=True) + "\n", "utf-8")
    baseline = json.loads(BASELINE.read_text("utf-8"))
    print(f"model={provider.model} mode={'live' if args.live else 'offline'}")
    print(_table(report, baseline))
    failures = gate(report, baseline)
    for failure in failures:
        print(f"FAIL {failure}")
    print("eval gate: " + ("FAILED" if failures else "passed"))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
