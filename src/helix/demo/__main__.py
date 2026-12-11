"""`python -m helix.demo`: the whole application with the demo batch, on this machine only.

Same batch and same two processes as the public demo (ADR-0014, ADR-0016), but in a temporary
directory that is deleted at the end: `data/helix.db`, `data/storage` and `.env` are never used.
The web interface comes from `web/dist`; if it is missing it is built with Node (24+).
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from helix.adapters.extraction.llm.provider import KEY_ENV, MODE_ENV, MODEL_ENV, RECORDINGS_ENV
from helix.application.approval import LIMIT_ENV
from helix.demo.batch import build, inbox
from helix.demo.supervisor import LOCAL_HOST, listening, serve
from helix.eval.pipeline import ROOT
from helix.logging import configure_logging
from helix.settings import WEB_DIR_ENV

PORT = 8000
WEB = ROOT / "web"
APPROVAL_LIMIT = "150.00"  # same as the Dockerfile: the approvals page opens with payables


def demo_environment() -> None:
    """Recorded answers and the demo's approval limit, whatever the caller's shell has set."""
    for name in (KEY_ENV, MODEL_ENV):
        os.environ.pop(name, None)
    os.environ[MODE_ENV] = "offline"
    os.environ[RECORDINGS_ENV] = str(ROOT / "data" / "llm_recordings")
    os.environ[LIMIT_ENV] = APPROVAL_LIMIT


def ensure_web() -> Path:
    """`web/dist`, built now if absent; without Node, say how to run it without Node."""
    dist = WEB / "dist"
    if (dist / "index.html").is_file():
        return dist
    npm = shutil.which("npm")
    if npm is None:
        sys.exit(
            "web/dist não existe e o Node 24+ não foi encontrado. Instale o Node, ou rode a "
            "imagem (sem Node): docker build -t helix-demo . && "
            "docker run -p 10000:10000 helix-demo"
        )
    print("Construindo a interface (npm ci && npm run build)...", flush=True)
    for step in ([npm, "ci"], [npm, "run", "build"]):
        if subprocess.run(step, cwd=WEB).returncode:  # noqa: S603  # fixed commands, no shell
            sys.exit(f"Falhou: {' '.join(step[1:])} em web/")
    return dist


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.demo", description=__doc__)
    parser.add_argument(
        "--port", type=int, default=PORT, help="interface and API (default %(default)s)"
    )
    args = parser.parse_args()
    if listening(args.port):
        sys.exit(f"A porta {args.port} já está em uso. Escolha outra com --port.")

    os.environ[WEB_DIR_ENV] = str(ensure_web())
    demo_environment()
    with tempfile.TemporaryDirectory(prefix="helix-demo-", ignore_cleanup_errors=True) as tmp:
        state = Path(tmp) / "state"
        files = inbox(ROOT / "data" / "demo")
        print(f"Processando {len(files)} documentos de demonstração...", flush=True)
        print(json.dumps(build(state, ROOT / "data" / "demo", files)), flush=True)
        print(f"Abrindo em http://{LOCAL_HOST}:{args.port} (Ctrl+C encerra)", flush=True)
        configure_logging()
        code = serve(state, args.port, host=LOCAL_HOST)
    sys.exit(code)


if __name__ == "__main__":
    main()
