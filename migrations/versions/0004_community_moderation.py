"""Add campaign corroboration, report feedback, and moderator audit actions."""
from alembic import op
import sqlalchemy as sa

revision = "0004_community_moderation"
down_revision = "0003_report_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("role", sa.String(length=20), nullable=False, server_default="user"))
    op.create_table(
        "campaign_corroborations",
        sa.Column("campaign_id", sa.String(length=36), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "report_feedback",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("report_id", sa.String(length=36), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reporter_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("feedback_type", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reviewed_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("report_id", "reporter_id", name="uq_report_feedback_reporter"),
    )
    op.create_index("ix_report_feedback_report_id", "report_feedback", ["report_id"])
    op.create_index("ix_report_feedback_reporter_id", "report_feedback", ["reporter_id"])
    op.create_index("ix_report_feedback_status", "report_feedback", ["status"])
    op.create_table(
        "moderation_actions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("actor_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("campaign_id", sa.String(length=36), sa.ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True),
        sa.Column("report_id", sa.String(length=36), sa.ForeignKey("reports.id", ondelete="SET NULL"), nullable=True),
        sa.Column("feedback_id", sa.String(length=36), sa.ForeignKey("report_feedback.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("prior_status", sa.String(length=20), nullable=True),
        sa.Column("new_status", sa.String(length=20), nullable=True),
        sa.Column("prior_assessment", sa.String(length=30), nullable=True),
        sa.Column("new_assessment", sa.String(length=30), nullable=True),
        sa.Column("note", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_moderation_actions_actor_id", "moderation_actions", ["actor_id"])
    op.create_index("ix_moderation_actions_campaign_id", "moderation_actions", ["campaign_id"])
    op.create_index("ix_moderation_actions_report_id", "moderation_actions", ["report_id"])


def downgrade() -> None:
    op.drop_index("ix_moderation_actions_report_id", table_name="moderation_actions")
    op.drop_index("ix_moderation_actions_campaign_id", table_name="moderation_actions")
    op.drop_index("ix_moderation_actions_actor_id", table_name="moderation_actions")
    op.drop_table("moderation_actions")
    op.drop_index("ix_report_feedback_status", table_name="report_feedback")
    op.drop_index("ix_report_feedback_reporter_id", table_name="report_feedback")
    op.drop_index("ix_report_feedback_report_id", table_name="report_feedback")
    op.drop_table("report_feedback")
    op.drop_table("campaign_corroborations")
    op.drop_column("users", "role")
