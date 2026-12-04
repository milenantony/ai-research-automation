from datetime import datetime
from enum import Enum
from uuid import UUID
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.pdf_ingestion import PdfIngestionStatus
from app.services.insight_extraction import CitedInsight

class ResearchJobStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


PaperSearchTerms = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class TopicRefinementRequest(BaseModel):
    topic: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]


class TopicRefinementResponse(BaseModel):
    research_question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]
    keywords: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]] = Field(
        min_length=1, max_length=8,
    )
    search_phrases: list[PaperSearchTerms] = Field(min_length=1, max_length=5)
    scope: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=800)]


class ResearchJobCreate(BaseModel):
    topic: str = Field(
        min_length=5,
        max_length=500,
        description="The research question or topic used for analysis",
    )
    search_terms: PaperSearchTerms | None = None
    research_scope: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)] | None = None


class ResearchJobUpdate(BaseModel):
    research_scope: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)] | None = None
    topic: str = Field(
        min_length=5,
        max_length=500,
        description="The updated research question or topic used for analysis",
    )
    search_terms: PaperSearchTerms | None = Field(
        default=None,
        description="Omit to keep saved terms or send null to search using the research question",
    )


class ResearchJobSearchTermsUpdate(BaseModel):
    search_terms: PaperSearchTerms | None


OptionalReportSection = Literal["literature_review", "methods_comparison", "research_gaps"]


class ReportPreferencesUpdate(BaseModel):
    hidden_report_sections: set[OptionalReportSection]


class ResearchJobResponse(BaseModel):
    id: UUID
    topic: str
    search_terms: str | None = None
    research_scope: str | None = None
    hidden_report_sections: list[OptionalReportSection] = Field(default_factory=list)
    status: ResearchJobStatus
    created_at: datetime
class ResearchSummaryRequest(BaseModel):
    research_context: str = Field(
        min_length=1,
        description="Research material used to generate the summary",
    )
class ResearchSummaryResponse(BaseModel):
    job_id: UUID
    topic: str
    summary: str
class SavedResearchSummaryResponse(ResearchSummaryResponse):
    id: UUID
    paper_ids: list[UUID]
    created_at: datetime

class PaperSearchRequest(BaseModel):
    broaden_if_empty: bool = False
    max_results: int = Field(
        default=10,
        ge=1,
        le=100,
        description="Maximum number of papers to retrieve from each provider",
    )
    refine_query: bool = Field(
        default=False,
        description="Refine the research question before searching when no search terms are saved",
    )
class LinkedPaperSummaryRequest(BaseModel):
    paper_ids: list[UUID] = Field(
        min_length=1,
        description="Linked paper IDs to summarize, in the requested order",
    )

class GapAnalysisRequest(BaseModel):
    paper_ids: list[UUID] = Field(
        min_length=1,
        description="Human-selected linked paper IDs, in evidence order",
    )

class ResearchGap(BaseModel):
    category: Literal["author_reported_limitation", "inferred_gap"]
    description: str
    supporting_paper_ids: list[UUID] = Field(min_length=1)
    evidence: str
    cited_insights: list[CitedInsight] = Field(default_factory=list)
    review_status: Literal["pending", "approved", "rejected"] = "pending"

class GapAnalysisResponse(BaseModel):
    job_id: UUID
    topic: str
    gaps: list[ResearchGap]

class SavedGapAnalysisResponse(GapAnalysisResponse):
    id: UUID
    selected_paper_ids: list[UUID]
    created_at: datetime
class GapReviewRequest(BaseModel):
    gap_index: int = Field(ge=0, description="Zero-based position in the saved gaps")
    review_status: Literal["approved", "rejected"]
class ReportRequest(BaseModel):
    summary_id: UUID
    gap_analysis_id: UUID | None = None

class ReportReviewRequest(BaseModel):
    revision: UUID
    decision: Literal["approved", "revision_requested"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None = None


class ReportReviewResponse(BaseModel):
    revision: UUID
    status: Literal["pending_review", "approved", "revision_requested"]
    note: str | None


class ReportResponse(BaseModel):
    job_id: UUID
    summary_id: UUID
    gap_analysis_id: UUID | None
    report: str
class ResearchPaperResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    external_id: str
    source: str
    title: str
    abstract: str | None
    authors: list[str]
    published_date: datetime | None
    paper_url: str | None
    pdf_url: str | None
    pdf_ingestion_status: PdfIngestionStatus = "no_pdf"
    doi: str | None
    created_at: datetime