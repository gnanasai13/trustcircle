"""Persist provider threat intelligence lookups and cache metadata."""
from alembic import op
import sqlalchemy as sa

revision = "0006_threat_intel"
down_revision = "0005_async_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "threat_intel_matches",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("report_id", sa.String(length=36), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("indicator_value", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("cached", sa.Boolean(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_checked_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_threat_intel_matches_report_id", "threat_intel_matches", ["report_id"])
    op.create_index("ix_threat_intel_matches_provider", "threat_intel_matches", ["provider"])
    op.create_index("ix_threat_intel_matches_indicator_value", "threat_intel_matches", ["indicator_value"])
    op.create_index("ix_threat_intel_matches_status", "threat_intel_matches", ["status"])
    op.create_index("ix_threat_intel_matches_source_checked_at", "threat_intel_matches", ["source_checked_at"])


def downgrade() -> None:
    op.drop_index("ix_threat_intel_matches_source_checked_at", table_name="threat_intel_matches")
    op.drop_index("ix_threat_intel_matches_status", table_name="threat_intel_matches")
    op.drop_index("ix_threat_intel_matches_indicator_value", table_name="threat_intel_matches")
    op.drop_index("ix_threat_intel_matches_provider", table_name="threat_intel_matches")
    op.drop_index("ix_threat_intel_matches_report_id", table_name="threat_intel_matches")
    op.drop_table("threat_intel_matches")
