import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ResearchJob(Base):
    __tablename__ = "research_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", name="fk_research_jobs_owner_id"), index=True
    )

    topic: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    search_terms: Mapped[str | None] = mapped_column(String(500), nullable=True)
    research_scope: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="PENDING",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    hidden_report_sections: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    report_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_revision: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    report_review_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    report_review_note: Mapped[str | None] = mapped_column(Text, nullable=True)