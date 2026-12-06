"""`python -m helix.adapters.extraction.llm`: run the AI extractor over the scanned demo boletos.

Offline (default) replays the recordings; `HELIX_LLM_MODE=live` calls Gemini and records the
answers that are missing. Prints per-field accuracy against the ground truth.
"""

import argparse
import json
from pathlib import Path

from helix.adapters.extraction.llm.extractor import BoletoExtraction, extract_boleto
from helix.adapters.extraction.llm.provider import LLMUnavailableError, provider_from_env
from helix.logging import configure_logging

FIELDS = ("digitable_line", "beneficiary_cnpj", "amount", "due_date", "document_number", "order_id")


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.adapters.extraction.llm")
    parser.add_argument("--demo", type=Path, default=Path("data/demo"))
    args = parser.parse_args()
    configure_logging()
    provider = provider_from_env()
    hits = dict.fromkeys(FIELDS, 0)
    total = failures = 0
    for truth_path in sorted((args.demo / "gabarito").glob("escaneado_*.json")):
        truth = json.loads(truth_path.read_text(encoding="utf-8"))
        total += 1
        try:
            got: BoletoExtraction = extract_boleto(
                (args.demo / truth["file"]).read_bytes(), provider, truth_path.stem
            )
        except LLMUnavailableError, ValueError:
            failures += 1
            continue
        for field in FIELDS:
            hits[field] += getattr(got, field) == truth["expected_fields"][field]
    print(f"documents={total} failures={failures} model={provider.model}")
    for field in FIELDS:
        print(f"{field}\t{hits[field]}/{total}")
    print(f"all_fields\t{sum(hits.values())}/{total * len(FIELDS)}")


if __name__ == "__main__":
    main()
