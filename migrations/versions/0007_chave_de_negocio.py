"""chave de negocio do documento (C03)

Revision ID: 0007_business_key
Revises: 0006_idempotency_per_user
Create Date: 2026-12-05

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007_business_key"
down_revision: str | Sequence[str] | None = "0006_idempotency_per_user"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("business_key", sa.String(length=64), nullable=True))
        batch.create_unique_constraint(op.f("uq_documents_business_key"), ["business_key"])


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint(op.f("uq_documents_business_key"), type_="unique")
        batch.drop_column("business_key")
