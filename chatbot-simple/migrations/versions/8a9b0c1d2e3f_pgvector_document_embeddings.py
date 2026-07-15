"""pgvector document embeddings

Revision ID: 8a9b0c1d2e3f
Revises: 6f8a0b1c2d3e
Create Date: 2026-07-15 00:00:00.000000

"""
from __future__ import annotations

import os
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8a9b0c1d2e3f"
down_revision: Union[str, None] = "6f8a0b1c2d3e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def embedding_dimensions() -> int:
    try:
        return max(1, int(os.getenv("EMBEDDING_DIMENSIONS", "256").strip()))
    except (TypeError, ValueError):
        return 256


def pgvector_index_type() -> str:
    value = os.getenv("PGVECTOR_INDEX_TYPE", "hnsw").strip().lower()
    return value if value in {"hnsw", "ivfflat"} else "hnsw"


def int_from_env(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default)).strip()))
    except (TypeError, ValueError):
        return max(minimum, default)


def upgrade() -> None:
    bind = op.get_bind()

    if bind.dialect.name != "postgresql":
        op.add_column(
            "document_chunks",
            sa.Column("user_id", sa.String(length=128), nullable=False, server_default=""),
        )
        op.execute(
            """
            UPDATE document_chunks
            SET user_id = (
                SELECT documents.user_id
                FROM documents
                WHERE documents.id = document_chunks.document_id
            )
            WHERE user_id = ''
            """
        )
        op.add_column("document_chunks", sa.Column("embedding_vector", sa.Text(), nullable=True))
        op.create_index("ix_document_chunks_user_document", "document_chunks", ["user_id", "document_id"])
        return

    dimensions = embedding_dimensions()
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("document_chunks", sa.Column("user_id", sa.String(length=128), nullable=True))
    op.execute(
        """
        UPDATE document_chunks
        SET user_id = documents.user_id
        FROM documents
        WHERE document_chunks.document_id = documents.id
          AND (document_chunks.user_id IS NULL OR document_chunks.user_id = '')
        """
    )
    op.alter_column("document_chunks", "user_id", nullable=False)
    op.create_foreign_key(
        "fk_document_chunks_user_id_users",
        "document_chunks",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.execute(f"ALTER TABLE document_chunks ADD COLUMN embedding_vector vector({dimensions})")
    op.execute(
        f"""
        UPDATE document_chunks
        SET embedding_vector = embedding::vector
        WHERE embedding_vector IS NULL
          AND embedding IS NOT NULL
          AND embedding != ''
          AND embedding ~ '^\\s*\\['
          AND jsonb_typeof(embedding::jsonb) = 'array'
          AND jsonb_array_length(embedding::jsonb) = {dimensions}
        """
    )
    op.create_index("ix_document_chunks_user_document", "document_chunks", ["user_id", "document_id"])

    if pgvector_index_type() == "ivfflat":
        lists = int_from_env("PGVECTOR_IVFFLAT_LISTS", 100)
        op.execute(
            f"""
            CREATE INDEX ix_document_chunks_embedding_vector_ivfflat
            ON document_chunks
            USING ivfflat (embedding_vector vector_cosine_ops)
            WITH (lists = {lists})
            WHERE embedding_vector IS NOT NULL
            """
        )
    else:
        hnsw_m = int_from_env("PGVECTOR_HNSW_M", 16, minimum=2)
        hnsw_ef_construction = int_from_env("PGVECTOR_HNSW_EF_CONSTRUCTION", 64, minimum=4)
        op.execute(
            f"""
            CREATE INDEX ix_document_chunks_embedding_vector_hnsw
            ON document_chunks
            USING hnsw (embedding_vector vector_cosine_ops)
            WITH (m = {hnsw_m}, ef_construction = {hnsw_ef_construction})
            WHERE embedding_vector IS NOT NULL
            """
        )


def downgrade() -> None:
    bind = op.get_bind()

    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_document_chunks_embedding_vector_hnsw")
        op.execute("DROP INDEX IF EXISTS ix_document_chunks_embedding_vector_ivfflat")
        op.drop_constraint("fk_document_chunks_user_id_users", "document_chunks", type_="foreignkey")
    op.drop_index("ix_document_chunks_user_document", table_name="document_chunks")
    op.drop_column("document_chunks", "embedding_vector")
    op.drop_column("document_chunks", "user_id")
