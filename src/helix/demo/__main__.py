"""`python -m helix.demo`: the whole application with the demo batch, on this machine only.

Same batch and same three processes as the public demo (ADR-0014), but in a temporary directory
that is deleted at the end: `data/helix.db`, `data/storage` and `.env` are never used.
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from helix.adapters.extraction.llm.provider import KEY_ENV, MODE_ENV, MODEL_ENV, RECORDINGS_ENV
from helix.application.approval import LIMIT_ENV
from helix.demo.batch import build, inbox
from helix.demo.supervisor import API_HOST, API_PORT, listening, serve
from helix.eval.pipeline import ROOT
from helix.logging import configure_logging

UI_PORT = 8501
APPROVAL_LIMIT = "150.00"  # same as the Dockerfile: the approvals page opens with payables


def demo_environment() -> None:
    """Recorded answers and the demo's approval limit, whatever the caller's shell has set."""
    for name in (KEY_ENV, MODEL_ENV):
        os.environ.pop(name, None)
    os.environ[MODE_ENV] = "offline"
    os.environ[RECORDINGS_ENV] = str(ROOT / "data" / "llm_recordings")
    os.environ[LIMIT_ENV] = APPROVAL_LIMIT


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.demo", description=__doc__)
    parser.add_argument("--port", type=int, default=UI_PORT, help="page (default %(default)s)")
    parser.add_argument("--api-port", type=int, default=API_PORT, help="API (default %(default)s)")
    args = parser.parse_args()
    if args.port == args.api_port:
        parser.error("--port e --api-port precisam ser diferentes")
    for option, port in (("--port", args.port), ("--api-port", args.api_port)):
        if listening(port):
            sys.exit(f"A porta {port} já está em uso. Escolha outra com {option}.")

    demo_environment()
    with tempfile.TemporaryDirectory(prefix="helix-demo-", ignore_cleanup_errors=True) as tmp:
        state = Path(tmp) / "state"
        files = inbox(ROOT / "data" / "demo")
        print(f"Processando {len(files)} documentos de demonstração...", flush=True)
        print(json.dumps(build(state, ROOT / "data" / "demo", files)), flush=True)
        print(f"Abrindo em http://{API_HOST}:{args.port} (Ctrl+C encerra)", flush=True)
        configure_logging()
        code = serve(state, args.port, host=API_HOST, api_port=args.api_port)
    sys.exit(code)


if __name__ == "__main__":
    main()
