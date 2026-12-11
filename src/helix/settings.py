"""Environment-driven locations shared by the API and the worker."""

import os
from pathlib import Path

DEFAULT_STORAGE_DIR = Path("data/storage")


def storage_dir() -> Path:
    return Path(os.environ.get("HELIX_STORAGE_DIR") or DEFAULT_STORAGE_DIR)


UPLOAD_LIMIT_ENV = "HELIX_API_MAX_UPLOADS"
UPLOAD_WINDOW_ENV = "HELIX_API_UPLOAD_WINDOW_SECONDS"
DEFAULT_UPLOAD_LIMIT = 20
DEFAULT_UPLOAD_WINDOW_SECONDS = 3600


def _non_negative(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip() or str(default)
    if not raw.isdecimal():
        raise ValueError(f"{name} must be a non-negative integer")
    return int(raw)


def upload_limit() -> int:
    """Uploads the whole server accepts per window (T13); 0 refuses every upload."""
    return _non_negative(UPLOAD_LIMIT_ENV, DEFAULT_UPLOAD_LIMIT)


def upload_window_seconds() -> int:
    window = _non_negative(UPLOAD_WINDOW_ENV, DEFAULT_UPLOAD_WINDOW_SECONDS)
    if window < 1:
        raise ValueError(f"{UPLOAD_WINDOW_ENV} must be at least 1")
    return window
