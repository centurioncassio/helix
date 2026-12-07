"""`python -m helix.demo.batch DIR`: the processed demo state (SQLite + files) in an empty DIR.

Runs while the image is built: the free plan's 0.1 CPU would take minutes to do it at boot, so
the boot only copies this state (ADR-0014). Same path as production: upload -> worker -> rules.
"""

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import DocumentRow, PayableRow
from helix.adapters.extraction.readers import default_readers
from helix.adapters.ingestion.upload import ingest_upload
from helix.application.approval import approval_limit
from helix.application.process_document import Processor
from helix.application.worker import RetryPolicy, run_once
from helix.domain.document import DocumentKind
from helix.eval.pipeline import ROOT, seed_truth_orders

DATABASE = "helix.db"
STORAGE = "storage"
SCANNED_DANFES = 5
PENDING = frozenset({"received", "extracted", "validated"})


def inbox(demo: Path, scanned_danfes: int = SCANNED_DANFES) -> list[tuple[Path, DocumentKind]]:
    """A mixed inbox where each document arrives once (a second copy would only be a C03).

    Boletos come scanned when a scan exists; the first NF-e with a scanned DANFE come as the scan.
    """
    scans = {p.stem.removeprefix("danfe_escaneado_"): p for p in _pdfs(demo, "danfe_escaneado_*")}
    chosen = dict(sorted(scans.items())[:scanned_danfes])
    nfes = [
        chosen.get(p.stem.removeprefix("nfe_"), p)
        for p in sorted((demo / "nfe").glob("nfe_*.xml"))
        if "reenvio" not in p.stem
    ]
    boletos = [
        scan if (scan := demo / "escaneado" / f"escaneado_{p.name}").exists() else p
        for p in sorted((demo / "boleto").glob("boleto_*.pdf"))
    ]
    return [(p, DocumentKind.NFE) for p in nfes] + [(p, DocumentKind.BOLETO) for p in boletos]


def _pdfs(demo: Path, pattern: str) -> list[Path]:
    return sorted((demo / "escaneado").glob(f"{pattern}.pdf"))


def _orders(demo: Path) -> list[dict[str, Any]]:
    files = sorted((demo / "gabarito").glob("nfe_*.json"))
    return [json.loads(p.read_text("utf-8")) for p in files if "reenvio" not in p.stem]


def build(target: Path, demo: Path, files: list[tuple[Path, DocumentKind]]) -> dict[str, Any]:
    """Create the database, upload `files`, drain the worker; returns the counts by state."""
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise FileExistsError(f"{target} is not empty")
    url = f"sqlite:///{target / DATABASE}"
    config = Config(ROOT / "alembic.ini")
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "head")
    engine = make_engine(url)
    try:
        with Session(engine) as s, s.begin():
            seed_truth_orders(s, _orders(demo))
            for path, kind in files:
                ingest_upload(
                    s, target / STORAGE, path.read_bytes(), path.name, kind, datetime.now(UTC)
                )
        step = Processor(engine, target / STORAGE, default_readers(), approval_limit()).step()
        while run_once(engine, "demo-batch", step, datetime.now(UTC), RetryPolicy()) is not None:
            pass
        with Session(engine) as s:
            documents = Counter(s.scalars(select(DocumentRow.state)))
            payables = Counter(s.scalars(select(PayableRow.state)))
            s.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))  # the .db file alone is complete
    finally:
        engine.dispose()
    if PENDING & documents.keys():
        raise RuntimeError(f"batch not fully processed: {dict(documents)}")
    return {"documents": dict(documents), "payables": dict(payables)}


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.demo.batch", description=__doc__)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    demo = ROOT / "data" / "demo"
    json.dump(build(args.target, demo, inbox(demo)), sys.stdout)
    print()


if __name__ == "__main__":
    main()
