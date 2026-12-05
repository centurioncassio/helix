"""idempotency-key escopada por usuario

Revision ID: 0006_idempotency_per_user
Revises: 0005_idempotency
Create Date: 2026-12-05

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006_idempotency_per_user"
down_revision: str | Sequence[str] | None = "0005_idempotency"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("idempotency_keys", recreate="always") as batch:
        batch.add_column(
            sa.Column("user_id", sa.String(length=64), nullable=False, server_default="")
        )
        batch.drop_constraint("pk_idempotency_keys", type_="primary")
        batch.create_primary_key("pk_idempotency_keys", ["user_id", "key"])
    with op.batch_alter_table("idempotency_keys") as batch:
        batch.alter_column("user_id", server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM idempotency_keys WHERE user_id <> ''")
    with op.batch_alter_table("idempotency_keys", recreate="always") as batch:
        batch.drop_constraint("pk_idempotency_keys", type_="primary")
        batch.create_primary_key("pk_idempotency_keys", ["key"])
        batch.drop_column("user_id")
