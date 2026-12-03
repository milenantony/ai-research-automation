"""Store editable paper search terms independently of the research question."""

from alembic import op
import sqlalchemy as sa


revision = "0009_add_job_search_terms"
down_revision = "0008_research_paper_full_text"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("research_jobs", sa.Column("search_terms", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("research_jobs", "search_terms")
