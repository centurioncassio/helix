"""The built web interface is served by the API on the same origin (ADR-0016, #115)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from helix.adapters.api.app import create_app
from helix.adapters.db.engine import make_engine

_ROOT = Path(__file__).resolve().parents[2]
_INDEX = '<!doctype html><div id="root"></div><script type="module" src="/assets/app.js"></script>'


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


@pytest.fixture
def web(tmp_path: Path) -> Path:
    site = tmp_path / "dist"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(_INDEX)
    (site / "assets" / "app.js").write_text("console.log(1)")
    return site


def _client(engine: Engine, tmp_path: Path, web_dir: Path | None) -> TestClient:
    return TestClient(create_app(engine, tmp_path / "files", web_dir=web_dir))


def test_page_asset_and_api_share_one_origin(engine: Engine, tmp_path: Path, web: Path) -> None:
    client = _client(engine, tmp_path, web)
    page = client.get("/")
    assert page.status_code == 200 and '<div id="root">' in page.text
    assert page.headers["x-content-type-options"] == "nosniff"
    assert client.get("/assets/app.js").text == "console.log(1)"
    summary = client.get("/api/v1/summary")
    assert summary.status_code == 200 and summary.json()["documents_total"] == 0


def test_a_client_route_opens_the_interface(engine: Engine, tmp_path: Path, web: Path) -> None:
    page = _client(engine, tmp_path, web).get("/aprovacoes")
    assert page.status_code == 200 and page.text == _INDEX


def test_an_unknown_api_path_stays_a_json_404_not_the_interface(
    engine: Engine, tmp_path: Path, web: Path
) -> None:
    miss = _client(engine, tmp_path, web).get("/api/v1/nope")
    assert miss.status_code == 404
    assert miss.headers["content-type"].startswith("application/problem+json")


def test_without_web_dir_the_api_serves_only_the_api(engine: Engine, tmp_path: Path) -> None:
    client = _client(engine, tmp_path, None)
    assert client.get("/").status_code == 404
    assert client.get("/api/v1/summary").status_code == 200
