from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ResearchWorkflowRun(Base):
    __tablename__ = "research_workflow_runs"

    job_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_jobs.id", ondelete="CASCADE"), primary_key=True
    )
    topic: Mapped[str] = mapped_column(String(500))
    paper_tasks: Mapped[list] = mapped_column(JSON)
    stage: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24))
    summary_id: Mapped[UUID | None] = mapped_column(Uuid)
    gap_analysis_id: Mapped[UUID | None] = mapped_column(Uuid)
    retry_count: Mapped[int] = mapped_column(default=0, server_default="0")
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    topic_suggestions: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    @property
    def can_continue_partial(self) -> bool:
        return (
            self.stage == "insights" and self.status == "failed"
            and all(task["status"] in {"completed", "failed"} for task in self.paper_tasks)
            and any(task["status"] == "failed" for task in self.paper_tasks)
            and any(
                task["status"] == "completed" and (task.get("insight_count") or 0) > 0
                for task in self.paper_tasks
            )
        )
