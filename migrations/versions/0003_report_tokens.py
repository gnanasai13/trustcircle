"""Store normalized message tokens for near-duplicate correlation."""
from alembic import op
import sqlalchemy as sa

revision = "0003_report_tokens"
down_revision = "0002_campaigns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_tokens",
        sa.Column("report_id", sa.String(length=36), sa.ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("token", sa.String(length=64), primary_key=True),
    )
    op.create_index("ix_report_tokens_token", "report_tokens", ["token"])


def downgrade() -> None:
    op.drop_index("ix_report_tokens_token", table_name="report_tokens")
    op.drop_table("report_tokens")
