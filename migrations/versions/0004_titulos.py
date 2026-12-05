"""titulos a pagar

Revision ID: 0004_titulos
Revises: 0003_worker_lease
Create Date: 2026-12-05

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_titulos"
down_revision: str | Sequence[str] | None = "0003_worker_lease"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "payables",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("nfe_id", sa.String(length=36), nullable=False),
        sa.Column("supplier_cnpj", sa.String(length=14), nullable=False),
        sa.Column("order_id", sa.String(length=32), nullable=False),
        sa.Column("installment_number", sa.String(length=16), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.String(length=32), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("boleto_id", sa.String(length=36), nullable=True),
        sa.Column("corrected_by", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payables")),
        sa.UniqueConstraint("nfe_id", "installment_number", name=op.f("uq_payables_nfe_id")),
    )
    op.create_index(op.f("ix_payables_nfe_id"), "payables", ["nfe_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_payables_nfe_id"), table_name="payables")
    op.drop_table("payables")
