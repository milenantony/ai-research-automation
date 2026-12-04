"""Save report section preferences per research job."""

import sqlalchemy as sa
from alembic import op


revision = "0014_report_preferences"
down_revision = "0013_workflow_retries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("research_jobs", sa.Column("hidden_report_sections", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("research_jobs", "hidden_report_sections")
