"""Export the OpenAPI spec to docs/api/openapi.json; `--check` fails on drift (ADR-0011)."""

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import create_engine

from helix.adapters.api.app import create_app

SPEC_PATH = Path(__file__).resolve().parents[4] / "docs" / "api" / "openapi.json"


def render() -> str:
    app = create_app(create_engine("sqlite://"), Path("unused"))
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed spec differs")
    args = parser.parse_args(argv)
    spec = render()
    if args.check:
        current = SPEC_PATH.read_text(encoding="utf-8") if SPEC_PATH.exists() else ""
        if current != spec:
            print(f"{SPEC_PATH} is stale: run `uv run python -m helix.adapters.api.openapi`")
            return 1
        return 0
    SPEC_PATH.parent.mkdir(parents=True, exist_ok=True)
    SPEC_PATH.write_text(spec, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
