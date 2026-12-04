import logging
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_serializer
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.services.account_security import require_job_access
from app.models.research_job import ResearchJob
from app.models.research_job_papers import research_job_papers
from app.models.research_paper_insights import ResearchPaperInsights
from app.services.insight_extraction import (
    CitedInsight,
    passage_storage_available,
    InsightExtractionAgent,
    InsightCitationError,
)
from app.services.llm_exceptions import LLMConfigurationError, LLMProviderError
from app.services.passage_retrieval import RetrievedPassage


logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/research-jobs", tags=["Research Jobs"], dependencies=[Depends(require_job_access)]
)


class InsightExtractionRequest(BaseModel):
    paper_ids: list[UUID] = Field(min_length=1)
    limit: int = Field(default=5, ge=1, le=20)


class InsightExtractionResponse(BaseModel):
    job_id: UUID
    topic: str
    retrieved_paper_ids: list[UUID]
    insights: list[CitedInsight]


@router.post("/{job_id}/papers:extract-insights", response_model=InsightExtractionResponse)
def extract_paper_insights(
    job_id: UUID, request: InsightExtractionRequest, db: Session = Depends(get_db)
) -> InsightExtractionResponse:
    job = db.get(ResearchJob, job_id)
    if job is None:
        raise HTTPException(404, "Research job not found")
    if len(request.paper_ids) != len(set(request.paper_ids)):
        raise HTTPException(400, "Selected paper IDs must be unique")

    topic = job.topic
    passages, insights = _extract_insights(db, job_id, topic, request.paper_ids, limit=request.limit)
    return InsightExtractionResponse(
        job_id=job_id,
        topic=topic,
        retrieved_paper_ids=list(dict.fromkeys(passage.paper_id for passage in passages)),
        insights=insights,
    )


def _extract_insights(
    db: Session, job_id: UUID, topic: str, paper_ids: list[UUID], *, limit: int = 5
) -> tuple[list[RetrievedPassage], list[CitedInsight]]:
    try:
        if not passage_storage_available(db):
            raise HTTPException(503, "Passage retrieval is unavailable on this database")

        return InsightExtractionAgent().run(db, job_id, topic, paper_ids, limit=limit)
    except LLMConfigurationError as exc:
        db.rollback()
        raise HTTPException(503, "Insight extraction provider is not configured") from exc
    except InsightCitationError as exc:
        db.rollback()
        logger.warning("Could not verify insight quotes for job %s", job_id)
        raise HTTPException(
            502,
            "PaperX could not verify the source quotes. Retry this paper or use another source.",
        ) from exc
    except LLMProviderError as exc:
        db.rollback()
        logger.warning("Insight extraction provider failed for job %s: %s", job_id, exc)
        raise HTTPException(502, "Insight extraction provider returned an error") from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Passage storage failed for job %s", job_id)
        raise HTTPException(500, "Passage storage failed") from exc


class SavedPaperInsightsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: UUID
    paper_id: UUID
    topic: str
    insights: list[CitedInsight]
    generated_at: datetime

    @field_serializer("generated_at")
    def serialize_generated_at(self, value: datetime) -> datetime:
        return value.astimezone(timezone.utc)


def _linked_paper_topic(db: Session, job_id: UUID, paper_id: UUID, *, lock=False) -> str:
    statement = (
        select(ResearchJob.topic)
        .join(research_job_papers, research_job_papers.c.job_id == ResearchJob.id)
        .where(ResearchJob.id == job_id, research_job_papers.c.paper_id == paper_id)
    )
    if lock:
        statement = statement.with_for_update(of=(ResearchJob, research_job_papers))
    topic = db.scalar(statement)
    if topic is None:
        raise HTTPException(404, "Paper is not linked to this research job")
    return topic


@router.get("/{job_id}/papers/{paper_id}/insights", response_model=SavedPaperInsightsResponse | None)
def get_saved_paper_insights(
    job_id: UUID, paper_id: UUID, db: Session = Depends(get_db)
) -> ResearchPaperInsights | None:
    topic = _linked_paper_topic(db, job_id, paper_id)
    saved = db.get(ResearchPaperInsights, (job_id, paper_id))
    return saved if saved is not None and saved.topic == topic else None


@router.post("/{job_id}/papers/{paper_id}/insights", response_model=SavedPaperInsightsResponse)
def save_paper_insights(
    job_id: UUID, paper_id: UUID, db: Session = Depends(get_db)
) -> ResearchPaperInsights:
    return _generate_paper_insights(db, job_id, paper_id, retry=False)


@router.post("/{job_id}/papers/{paper_id}/insights:retry", response_model=SavedPaperInsightsResponse)
def retry_paper_insights(
    job_id: UUID, paper_id: UUID, db: Session = Depends(get_db)
) -> ResearchPaperInsights:
    return _generate_paper_insights(db, job_id, paper_id, retry=True)


def _generate_paper_insights(
    db: Session, job_id: UUID, paper_id: UUID, *, retry: bool
) -> ResearchPaperInsights:
    topic = _linked_paper_topic(db, job_id, paper_id)
    key = (job_id, paper_id)
    saved = db.get(ResearchPaperInsights, key)
    previous_generation = None
    if saved is not None and saved.topic == topic:
        if not retry:
            return saved
        previous_generation = saved.generated_at

    _, insights = _extract_insights(db, job_id, topic, [paper_id])
    try:
        # Extraction commits passage ingestion before calling the model.
        # Recheck the question and serialize writes only after extraction.
        current_topic = _linked_paper_topic(db, job_id, paper_id, lock=True)
        if current_topic != topic:
            raise HTTPException(409, "Research question changed during insight extraction")

        saved = db.get(ResearchPaperInsights, key, populate_existing=True)
        if saved is not None and saved.topic == topic:
            # A generation completed while this request was extracting.
            if saved.generated_at != previous_generation:
                db.commit()
                return saved
            if saved.insights and not insights:
                raise HTTPException(422, "Retry found no verified insights. Previous insights were kept.")

        if saved is None:
            saved = ResearchPaperInsights(job_id=job_id, paper_id=paper_id)
            db.add(saved)
        saved.topic = topic
        saved.insights = [
            insight.model_dump(mode="json", exclude={"source_page_url"}) for insight in insights
        ]
        saved.generated_at = datetime.now(timezone.utc)
        db.commit()
        return saved
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Could not save insights for job %s and paper %s", job_id, paper_id)
        raise HTTPException(500, "Could not save paper insights") from exc
