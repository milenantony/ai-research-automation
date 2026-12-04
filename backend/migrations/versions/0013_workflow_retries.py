"""Persist research workflow retry state."""

import sqlalchemy as sa
from alembic import op


revision = "0013_workflow_retries"
down_revision = "0012_guided_research_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("research_workflow_runs", sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("research_workflow_runs", sa.Column("retry_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("research_workflow_runs", "retry_at")
    op.drop_column("research_workflow_runs", "retry_count")
