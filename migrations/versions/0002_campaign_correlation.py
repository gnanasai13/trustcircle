"""Add normalized indicators and candidate campaign relationships."""
from alembic import op
import sqlalchemy as sa

revision = "0002_campaigns"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "indicators",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("value", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("kind", "value", name="uq_indicator_kind_value"),
    )
    op.create_index("ix_indicators_kind", "indicators", ["kind"])
    op.create_index("ix_indicators_value", "indicators", ["value"])
    op.create_table(
        "report_indicators",
        sa.Column("report_id", sa.String(length=36), sa.ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("indicator_id", sa.String(length=36), sa.ForeignKey("indicators.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "campaigns",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_campaigns_status", "campaigns", ["status"])
    op.create_table(
        "campaign_members",
        sa.Column("campaign_id", sa.String(length=36), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("report_id", sa.String(length=36), sa.ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("campaign_id", "report_id", name="uq_campaign_member"),
    )
    op.create_table(
        "campaign_relationships",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("campaign_id", sa.String(length=36), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("left_report_id", sa.String(length=36), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("right_report_id", sa.String(length=36), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("algorithm_version", sa.String(length=32), nullable=False),
        sa.Column("review_status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("campaign_id", "left_report_id", "right_report_id", name="uq_campaign_relationship"),
    )
    op.create_index("ix_campaign_relationships_campaign_id", "campaign_relationships", ["campaign_id"])


def downgrade() -> None:
    op.drop_index("ix_campaign_relationships_campaign_id", table_name="campaign_relationships")
    op.drop_table("campaign_relationships")
    op.drop_table("campaign_members")
    op.drop_index("ix_campaigns_status", table_name="campaigns")
    op.drop_table("campaigns")
    op.drop_table("report_indicators")
    op.drop_index("ix_indicators_value", table_name="indicators")
    op.drop_index("ix_indicators_kind", table_name="indicators")
    op.drop_table("indicators")
