"""Audit query: every payable traces back to its stored source file with its events (#17)."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine

from helix.adapters.db.trail import PayableLinks, StoredDocument, load_payable_links


@dataclass(frozen=True, slots=True)
class BrokenTrail:
    payable_id: str
    problems: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TrailReport:
    total: int
    broken: tuple[BrokenTrail, ...]

    @property
    def complete(self) -> int:
        return self.total - len(self.broken)


def _file_problem(label: str, doc: StoredDocument, storage_dir: Path) -> str | None:
    path = storage_dir / doc.content_hash
    if not path.is_file():
        return f"{label}: stored file missing ({doc.content_hash})"
    if hashlib.sha256(path.read_bytes()).hexdigest() != doc.content_hash:
        return f"{label}: stored file does not match its hash"
    return None


def _document_problems(
    label: str, doc: StoredDocument | None, doc_id: str, kind: str, storage_dir: Path
) -> list[str]:
    if doc is None:
        return [f"{label}: document {doc_id} not found"]
    problems = []
    if doc.kind != kind:
        problems.append(f"{label}: document {doc.id} is {doc.kind}, expected {kind}")
    if doc.events == 0:
        problems.append(f"{label}: document {doc.id} has no events in the trail")
    if (p := _file_problem(label, doc, storage_dir)) is not None:
        problems.append(p)
    return problems


def _problems(links: PayableLinks, storage_dir: Path) -> list[str]:
    problems = _document_problems("nfe", links.nfe, links.nfe_id, "nfe", storage_dir)
    if links.boleto_id is not None:
        problems += _document_problems(
            "boleto", links.boleto, links.boleto_id, "boleto", storage_dir
        )
    if links.payable_events == 0:
        problems.append("payable has no events in the trail")
    return problems


def verify_trail(engine: Engine, storage_dir: Path) -> TrailReport:
    """Per payable: NF-e (and boleto, once matched) -> stored file by hash -> trail events."""
    all_links = load_payable_links(engine)
    broken = tuple(
        BrokenTrail(links.payable_id, tuple(problems))
        for links in all_links
        if (problems := _problems(links, storage_dir))
    )
    return TrailReport(len(all_links), broken)
