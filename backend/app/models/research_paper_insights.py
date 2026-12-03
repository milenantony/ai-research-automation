from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKeyConstraint, JSON, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ResearchPaperInsights(Base):
    __tablename__ = "research_paper_insights"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "paper_id"],
            ["research_job_papers.job_id", "research_job_papers.paper_id"],
            ondelete="CASCADE",
        ),
    )

    job_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    paper_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    topic: Mapped[str] = mapped_column(String(500))
    insights: Mapped[list] = mapped_column(JSON)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
