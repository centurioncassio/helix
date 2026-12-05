import io
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pypdf import PdfWriter
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import ActionRow, DocumentRow
from helix.adapters.ingestion import upload
from helix.adapters.ingestion.upload import (
    IngestionRejectedError,
    detect_format,
    ingest_upload,
    safe_original_name,
)
from helix.domain.document import DocumentFormat, DocumentKind

_ROOT = Path(__file__).resolve().parents[2]
_AT = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
_XML = b'<?xml version="1.0" encoding="UTF-8"?><nfeProc></nfeProc>'


def _pdf(pages: int) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    url = f"sqlite:///{tmp_path / 'helix.db'}"
    config = Config(_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(_ROOT / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "head")
    engine = make_engine(url)
    yield engine
    engine.dispose()


def _ingest(engine: Engine, store: Path, content: bytes, name: str = "nota.xml") -> str:
    with Session(engine) as session, session.begin():
        result = ingest_upload(session, store, content, name, DocumentKind.NFE, _AT, "req-1")
    return result.document_id


def _count(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(DocumentRow)) or 0


def test_resend_creates_no_new_document(engine: Engine, tmp_path: Path) -> None:
    store = tmp_path / "store"
    first = _ingest(engine, store, _XML)
    with Session(engine) as session, session.begin():
        again = ingest_upload(session, store, _XML, "outro.xml", DocumentKind.NFE, _AT, "req-2")
    assert again.resent and again.document_id == first
    assert _count(engine) == 1
    with Session(engine) as session:
        actions = session.scalars(select(ActionRow)).all()
    assert [(a.entity_id, a.to_state) for a in actions] == [(first, "received")]


def test_file_is_stored_by_hash_and_name_is_only_metadata(engine: Engine, tmp_path: Path) -> None:
    store = tmp_path / "store"
    doc_id = _ingest(engine, store, _XML, name="../../x")
    files = list(store.iterdir())
    assert len(files) == 1 and len(files[0].name) == 64
    assert not (tmp_path / "x").exists() and not (tmp_path.parent / "x").exists()
    with Session(engine) as session:
        row = session.get_one(DocumentRow, doc_id)
    assert row.original_name == "x"
    assert row.content_hash == files[0].name
    assert row.format == "xml" and row.state == "received"


def test_renamed_exe_is_refused_with_415(engine: Engine, tmp_path: Path) -> None:
    with pytest.raises(IngestionRejectedError) as err:
        _ingest(engine, tmp_path / "store", b"MZ\x90\x00" + b"\x00" * 60, name="boleto.pdf")
    assert err.value.status == 415
    assert err.value.problem()["status"] == 415
    assert _count(engine) == 0


def test_zip_is_refused_with_415(engine: Engine, tmp_path: Path) -> None:
    with pytest.raises(IngestionRejectedError) as err:
        _ingest(engine, tmp_path / "store", b"PK\x03\x04" + b"\x00" * 26, name="nota.xml")
    assert err.value.status == 415


def test_file_over_size_limit_is_refused_with_413(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(upload, "MAX_BYTES", len(_XML) - 1)
    with pytest.raises(IngestionRejectedError) as err:
        _ingest(engine, tmp_path / "store", _XML)
    assert err.value.status == 413
    assert _count(engine) == 0
    assert not (tmp_path / "store").exists()


def test_default_size_limit_is_ten_megabytes(engine: Engine, tmp_path: Path) -> None:
    with pytest.raises(IngestionRejectedError) as err:
        _ingest(engine, tmp_path / "store", _XML + b" " * (10 * 1024 * 1024))
    assert err.value.status == 413


def test_pdf_page_limit(engine: Engine, tmp_path: Path) -> None:
    _ingest(engine, tmp_path / "store", _pdf(upload.MAX_PDF_PAGES), name="d.pdf")
    with pytest.raises(IngestionRejectedError) as err:
        _ingest(engine, tmp_path / "store", _pdf(upload.MAX_PDF_PAGES + 1), name="d.pdf")
    assert err.value.status == 413
    assert _count(engine) == 1


def test_corrupt_pdf_is_refused_with_415(engine: Engine, tmp_path: Path) -> None:
    with pytest.raises(IngestionRejectedError) as err:
        _ingest(engine, tmp_path / "store", b"%PDF-1.7\ngarbage", name="d.pdf")
    assert err.value.status == 415


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (_XML, DocumentFormat.XML),
        (b"\xef\xbb\xbf\n  <nfeProc/>", DocumentFormat.XML),
        (b"%PDF-1.7\n", DocumentFormat.PDF),
        (b"\x89PNG\r\n\x1a\n....", DocumentFormat.IMAGE),
        (b"\xff\xd8\xff\xe0....", DocumentFormat.IMAGE),
    ],
)
def test_detect_format_by_magic_bytes(content: bytes, expected: DocumentFormat) -> None:
    assert detect_format(content) is expected


@pytest.mark.parametrize("content", [b"", b"hello", b"GIF89a", b"<", b"< x"])
def test_unknown_content_is_refused(content: bytes) -> None:
    with pytest.raises(IngestionRejectedError):
        detect_format(content)


def test_safe_original_name_strips_paths_and_control_chars() -> None:
    assert safe_original_name("..\\..\\a\x00b.xml") == "ab.xml"
    assert len(safe_original_name("a" * 1000)) == 255


@pytest.mark.parametrize(
    "content",
    [
        b"<!DOCTYPE html><html><body/></html>",
        b"<HTML><script>x</script></HTML>",
        b'<?xml version="1.0"?>\n<!-- c --><svg xmlns="http://www.w3.org/2000/svg"/>',
        b"<svg:svg xmlns:svg='http://www.w3.org/2000/svg'/>",
        b"<!-- <a> --><html><body/></html>",
        b"<?pi <a> ?><svg/>",
    ],
)
def test_html_and_svg_are_refused_before_the_reader(content: bytes) -> None:
    with pytest.raises(IngestionRejectedError) as err:
        detect_format(content)
    assert err.value.status == 415


def test_boleto_declared_as_xml_is_refused(engine: Engine, tmp_path: Path) -> None:
    with Session(engine) as session, pytest.raises(IngestionRejectedError) as err:
        upload.ingest_upload(
            session, tmp_path, _XML, "b.xml", DocumentKind.BOLETO, datetime.now(UTC), "c1"
        )
    assert err.value.code == "kind-format-mismatch"
    assert _count(engine) == 0
