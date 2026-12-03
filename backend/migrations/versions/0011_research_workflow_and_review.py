"""Store research workflow checkpoints and report review decisions."""

from alembic import op
import sqlalchemy as sa


revision = "0011_workflow_and_review"
down_revision = "0010_research_paper_insights"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("research_jobs", sa.Column("research_scope", sa.Text()))
    op.add_column("research_jobs", sa.Column("report_revision", sa.Uuid()))
    op.add_column("research_jobs", sa.Column("report_review_status", sa.String(24)))
    op.add_column("research_jobs", sa.Column("report_review_note", sa.Text()))
    op.execute(
        "UPDATE research_jobs SET report_revision = id, report_review_status = 'pending_review' "
        "WHERE report_markdown IS NOT NULL"
    )
    op.create_table(
        "research_workflow_runs",
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("research_jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("topic", sa.String(500), nullable=False),
        sa.Column("paper_tasks", sa.JSON(), nullable=False),
        sa.Column("stage", sa.String(24), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("summary_id", sa.Uuid()),
        sa.Column("gap_analysis_id", sa.Uuid()),
        sa.Column("error", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("research_workflow_runs")
    for column in ("report_review_note", "report_review_status", "report_revision", "research_scope"):
        op.drop_column("research_jobs", column)
