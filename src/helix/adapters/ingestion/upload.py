"""Upload ingestion: closed type list by magic bytes, size/page limits, storage by hash (T2-T4, I1).

The watched folder is cut (risk R4): upload is the only entry point.
"""

import hashlib
import io
import logging
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from helix.adapters.db.audit import record_action
from helix.adapters.db.models import DocumentRow
from helix.domain.document import Document, DocumentFormat, DocumentKind, kind_accepts_format
from helix.logging import log_event

logger = logging.getLogger("helix.ingestion")

MAX_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 20
MAX_NAME_CHARS = 255

_PDF = b"%PDF-"
_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
_UTF8_BOM = b"\xef\xbb\xbf"
_XML_START = re.compile(rb"<(\?xml[\s?]|[A-Za-z_])")
# First element name, skipping the prolog, comments and DOCTYPE (which start with "<?" or "<!").
_FIRST_ELEMENT = re.compile(rb"<(?:[A-Za-z_][\w.\-]*:)?([A-Za-z_][\w.\-]*)")
_COMMENT_OR_PI = re.compile(rb"<!--.*?(?:-->|$)|<\?.*?(?:\?>|$)", re.S)
_MARKUP_NOT_XML = frozenset({b"html", b"svg"})
_UNSAFE_NAME_CHARS = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class IngestionRejectedError(Exception):
    """Refused upload, rendered by the API as RFC 9457 Problem Details."""

    status: int
    code: str
    title: str
    detail: str

    def problem(self) -> dict[str, Any]:
        return {
            "type": f"urn:helix:problem:{self.code}",
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class IngestionResult:
    document_id: str
    content_hash: str
    resent: bool


def detect_format(content: bytes) -> DocumentFormat:
    """T3: type comes from magic bytes only, never from the name or the Content-Type."""
    if content.startswith(_PDF):
        return DocumentFormat.PDF
    if content.startswith(_PNG) or content.startswith(_JPEG):
        return DocumentFormat.IMAGE
    head = content.removeprefix(_UTF8_BOM).lstrip(b" \t\r\n")
    if _XML_START.match(head):
        root = _FIRST_ELEMENT.search(_COMMENT_OR_PI.sub(b"", head[:4096]))
        if root is None or root.group(1).lower() not in _MARKUP_NOT_XML:
            return DocumentFormat.XML
    raise IngestionRejectedError(
        415, "unsupported-media-type", "Tipo de arquivo não aceito", "Aceitos: XML, PDF, PNG, JPEG."
    )


def _check_pdf_pages(content: bytes) -> None:
    try:
        pages = len(PdfReader(io.BytesIO(content)).pages)
    except (PdfReadError, ValueError, KeyError, RecursionError) as exc:
        raise IngestionRejectedError(
            415, "invalid-pdf", "PDF ilegível", "O PDF não pôde ser lido."
        ) from exc
    if pages > MAX_PDF_PAGES:
        raise IngestionRejectedError(
            413, "too-many-pages", "PDF grande demais", f"Máximo de {MAX_PDF_PAGES} páginas."
        )


def safe_original_name(name: str) -> str:
    """T4: keep only the base name, without control characters; it is metadata, never a path."""
    base = re.split(r"[\\/]", name)[-1]
    return _UNSAFE_NAME_CHARS.sub("", base)[:MAX_NAME_CHARS]


def _store(storage_dir: Path, content_hash: str, content: bytes) -> None:
    storage_dir.mkdir(parents=True, exist_ok=True)
    target = storage_dir / content_hash
    if target.exists():
        return
    tmp = storage_dir / f".{content_hash}.{uuid.uuid4().hex}.tmp"
    tmp.write_bytes(content)
    os.replace(tmp, target)


def ingest_upload(
    session: Session,
    storage_dir: Path,
    content: bytes,
    original_name: str,
    kind: DocumentKind,
    at: datetime,
) -> IngestionResult:
    """Validate, store by SHA-256 and register a RECEIVED document; resend returns the original."""
    if len(content) > MAX_BYTES:
        raise IngestionRejectedError(
            413, "payload-too-large", "Arquivo grande demais", f"Máximo de {MAX_BYTES} bytes."
        )
    fmt = detect_format(content)
    if not kind_accepts_format(kind, fmt):
        raise IngestionRejectedError(
            415,
            "kind-format-mismatch",
            "Tipo de documento incompatível com o arquivo",
            f"Documento {kind.value} não é aceito no formato {fmt.value}.",
        )
    if fmt is DocumentFormat.PDF:
        _check_pdf_pages(content)
    content_hash = hashlib.sha256(content).hexdigest()

    existing = _find(session, content_hash)
    if existing is not None:
        return IngestionResult(existing, content_hash, resent=True)

    _store(storage_dir, content_hash, content)
    transition = Document.receive(
        id=str(uuid.uuid4()),
        kind=kind,
        format=fmt,
        content_hash=content_hash,
        known_hashes=frozenset(),
        at=at,
    )
    doc = transition.entity
    try:
        with session.begin_nested():
            session.add(
                DocumentRow(
                    id=doc.id,
                    kind=doc.kind.value,
                    format=doc.format.value,
                    content_hash=doc.content_hash,
                    original_name=safe_original_name(original_name),
                    size_bytes=len(content),
                    state=doc.state.value,
                    attempts=doc.attempts,
                    received_at=at,
                )
            )
            session.flush()
            record_action(session, transition.action, doc.id)
            session.flush()
    except IntegrityError:
        winner = _find(session, content_hash)
        if winner is None:
            raise
        return IngestionResult(winner, content_hash, resent=True)
    log_event(logger, "document_received", doc.id, kind=kind.value, format=fmt.value)
    return IngestionResult(doc.id, content_hash, resent=False)


def _find(session: Session, content_hash: str) -> str | None:
    return session.scalar(select(DocumentRow.id).where(DocumentRow.content_hash == content_hash))
