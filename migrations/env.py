"""Alembic environment: URL from HELIX_DATABASE_URL (ADR-0006), metadata from the db adapter."""

import os
from logging.config import fileConfig

from alembic import context

from helix.adapters.db.engine import make_engine
from helix.adapters.db.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=os.environ.get("HELIX_DATABASE_URL") or config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = config.attributes.get("url")
    engine = make_engine(url)
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection, target_metadata=target_metadata, render_as_batch=True
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()  # a pooled connection would keep the SQLite file open


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
