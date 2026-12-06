"""extracoes versionadas (ADR-0015)

Revision ID: 0008_extractions
Revises: 0007_business_key
Create Date: 2026-12-05

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008_extractions"
down_revision: str | Sequence[str] | None = "0007_business_key"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "extractions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_extractions_document_id_documents"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extractions")),
        sa.UniqueConstraint("document_id", "version", name=op.f("uq_extractions_document_id")),
    )
    # Trigger syntax is dialect-specific; both dialects raise the same message (ADR-0006).
    postgres = op.get_context().dialect.name == "postgresql"
    if postgres:
        op.execute(
            "CREATE FUNCTION extractions_append_only() RETURNS trigger AS $$ "
            "BEGIN RAISE EXCEPTION 'extractions is append-only'; END $$ LANGUAGE plpgsql"
        )
    for operation in ("UPDATE", "DELETE"):
        if postgres:
            op.execute(
                f"CREATE TRIGGER extractions_no_{operation.lower()} BEFORE {operation} "
                "ON extractions FOR EACH ROW EXECUTE FUNCTION extractions_append_only()"
            )
        else:
            op.execute(
                f"CREATE TRIGGER extractions_no_{operation.lower()} BEFORE {operation} "
                "ON extractions BEGIN SELECT RAISE(ABORT, 'extractions is append-only'); END"
            )


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_context().dialect.name == "postgresql":
        op.execute("DROP TRIGGER extractions_no_delete ON extractions")
        op.execute("DROP TRIGGER extractions_no_update ON extractions")
        op.execute("DROP FUNCTION extractions_append_only()")
    else:
        op.execute("DROP TRIGGER extractions_no_delete")
        op.execute("DROP TRIGGER extractions_no_update")
    op.drop_table("extractions")
