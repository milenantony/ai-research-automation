"""Persist topic suggestions until the user approves a guided research workflow."""

from alembic import op
import sqlalchemy as sa


revision = "0012_guided_research_workflow"
down_revision = "0011_workflow_and_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("research_workflow_runs", sa.Column("topic_suggestions", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("research_workflow_runs", "topic_suggestions")
