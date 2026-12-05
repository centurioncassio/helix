"""Environment-driven locations shared by the API and the worker."""

import os
from pathlib import Path

DEFAULT_STORAGE_DIR = Path("data/storage")


def storage_dir() -> Path:
    return Path(os.environ.get("HELIX_STORAGE_DIR") or DEFAULT_STORAGE_DIR)
