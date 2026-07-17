"""upload reservations and durable message citations

Revision ID: a1b2c3d4e5f6
Revises: 8a9b0c1d2e3f
Create Date: 2026-07-16 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "8a9b0c1d2e3f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("storage_reserved_bytes", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("document_reserved_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("messages", sa.Column("citation_data", sa.Text(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("messages", "citation_data")
    op.drop_column("users", "document_reserved_count")
    op.drop_column("users", "storage_reserved_bytes")
