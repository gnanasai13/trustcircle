"""Store semantic message embeddings."""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "0008_message_embeddings"
down_revision = "0007_ai_analysis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    is_postgres = op.get_context().dialect.name == "postgresql"
    if is_postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        embedding_type = Vector(1536)
    else:
        embedding_type = sa.JSON()
    op.create_table(
        "message_embeddings",
        sa.Column("report_id", sa.String(length=36), sa.ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("dimensions", sa.Integer(), nullable=True),
        sa.Column("embedding", embedding_type, nullable=True),
        sa.Column("normalization_version", sa.String(length=40), nullable=False),
        sa.Column("failure_type", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_message_embeddings_status", "message_embeddings", ["status"])
    if is_postgres:
        op.create_index(
            "ix_message_embeddings_embedding_hnsw",
            "message_embeddings",
            ["embedding"],
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        )


def downgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        op.drop_index("ix_message_embeddings_embedding_hnsw", table_name="message_embeddings")
    op.drop_index("ix_message_embeddings_status", table_name="message_embeddings")
    op.drop_table("message_embeddings")
