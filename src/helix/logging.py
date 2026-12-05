"""Structured JSON logs with a correlation id and redaction of sensitive fields (ADR-0013, T7)."""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

REDACTED = "[REDACTED]"
CORRELATION_HEADER = "X-Correlation-ID"
_VALID_CORRELATION_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
_SENSITIVE_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "x-api-key",
        "gemini_api_key",
        "secret",
        "client_secret",
        "token",
        "access_token",
        "refresh_token",
        "password",
        "authorization",
        "credential",
        "credentials",
        "content",
    }
)
_SECRET_VALUE = re.compile(r"AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z_-]{16,}|Bearer\s+\S+")

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


def valid_correlation_id(value: str | None) -> bool:
    return value is not None and _VALID_CORRELATION_ID.fullmatch(value) is not None


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: REDACTED if str(k).lower() in _SENSITIVE_KEYS else _redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [_redact(v) for v in value]
    if isinstance(value, str):
        return _SECRET_VALUE.sub(REDACTED, value)
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        request_id = request_id_var.get()
        if request_id is not None:
            entry["request_id"] = request_id
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(_redact(entry), ensure_ascii=False, default=str)


def log_event(
    logger: logging.Logger, event: str, correlation_id: str | None = None, **fields: Any
) -> None:
    """Emit one JSON line; `correlation_id` is the document id (worker) or request id (API)."""
    if correlation_id is not None:
        fields = {"correlation_id": correlation_id, **fields}
    logger.info(event, extra={"fields": fields})


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger("helix")
    root.handlers[:] = [handler]
    root.setLevel(level)
    root.propagate = False
