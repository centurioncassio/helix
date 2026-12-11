"""App factory for `uvicorn --factory`: engine, storage and web files come from the environment."""

from fastapi import FastAPI

from helix.adapters.api.app import create_app
from helix.adapters.db.engine import make_engine
from helix.settings import storage_dir, web_dir


def create_default_app() -> FastAPI:
    return create_app(make_engine(), storage_dir(), web_dir=web_dir())
