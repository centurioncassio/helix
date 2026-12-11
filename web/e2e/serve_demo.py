"""Real API for the browser tests: the built interface and the processed demo batch, one origin.

Same batch as the demo (ADR-0014), in a temporary directory deleted at exit. No worker, so a
corrected document stays out of the queue and the counts the tests read do not move back. The
upload limit is small so the 429 path can be exercised.
"""

import argparse
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from helix.application.approval import LIMIT_ENV
from helix.demo.batch import build, inbox
from helix.demo.supervisor import LOCAL_HOST, listening
from helix.eval.pipeline import ROOT
from helix.settings import UPLOAD_LIMIT_ENV, WEB_DIR_ENV

UPLOADS_BEFORE_429 = 3


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    os.environ["HELIX_LLM_MODE"] = "offline"
    os.environ["HELIX_LLM_RECORDINGS_DIR"] = str(ROOT / "data" / "llm_recordings")
    os.environ[LIMIT_ENV] = "150.00"
    os.environ[UPLOAD_LIMIT_ENV] = str(UPLOADS_BEFORE_429)
    os.environ[WEB_DIR_ENV] = str(ROOT / "web" / "dist")
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    with tempfile.TemporaryDirectory(prefix="helix-e2e-", ignore_cleanup_errors=True) as tmp:
        state = Path(tmp) / "state"
        demo = ROOT / "data" / "demo"
        build(state, demo, inbox(demo))
        os.environ["HELIX_DATABASE_URL"] = f"sqlite:///{state / 'helix.db'}"
        os.environ["HELIX_STORAGE_DIR"] = str(state / "storage")
        api = subprocess.Popen(  # noqa: S603  # fixed command, no shell
            [
                *(sys.executable, "-m", "uvicorn", "--factory"),
                "helix.adapters.api.serve:create_default_app",
                *("--host", LOCAL_HOST, "--port", str(args.port)),
            ]
        )
        try:
            while not stop.is_set() and api.poll() is None:
                if listening(args.port):
                    print(f"ready on {LOCAL_HOST}:{args.port}", flush=True)
                    break
                time.sleep(0.2)
            while not stop.is_set() and api.poll() is None:
                time.sleep(0.2)
        finally:
            if api.poll() is None:
                api.terminate()
            try:
                api.wait(8)
            except subprocess.TimeoutExpired:
                api.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
