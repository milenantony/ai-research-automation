"""Save verified insights for each paper linked to a research job."""

from alembic import op
import sqlalchemy as sa


revision = "0010_research_paper_insights"
down_revision = "0009_add_job_search_terms"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_paper_insights",
        sa.Column("job_id", sa.Uuid(), primary_key=True),
        sa.Column("paper_id", sa.Uuid(), primary_key=True),
        sa.Column("topic", sa.String(500), nullable=False),
        sa.Column("insights", sa.JSON(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id", "paper_id"],
            ["research_job_papers.job_id", "research_job_papers.paper_id"],
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    op.drop_table("research_paper_insights")
