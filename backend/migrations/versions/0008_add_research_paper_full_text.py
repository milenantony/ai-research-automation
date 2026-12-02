"""Store extracted PDF passages and their physical page numbers."""

from alembic import op
import sqlalchemy as sa


revision = "0008_research_paper_full_text"
down_revision = "0007_add_accounts_and_job_owners"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_paper_full_text",
        sa.Column(
            "paper_id", sa.Uuid(), sa.ForeignKey("research_papers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("pdf_url", sa.Text(), nullable=False),
        sa.Column("passages", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("research_paper_full_text")
