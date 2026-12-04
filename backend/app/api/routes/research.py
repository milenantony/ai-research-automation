from app.services.research_workflow import ResearchWorkflow
import logging
from uuid import UUID, uuid4
from anyio import from_thread
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.dependencies import get_db
from app.models.account import Account
from app.models.research_job import ResearchJob
from app.services.account_security import current_account, require_job_access
from app.models.research_summary import ResearchSummary
from app.models.research_summary_papers import research_summary_papers
from app.schemas.research import SavedResearchSummaryResponse
from app.schemas.research import (
    ResearchJobCreate,
    ResearchJobResponse,
    ResearchJobStatus,
    ResearchJobUpdate,
    ResearchJobSearchTermsUpdate,
    ResearchSummaryRequest,
    ResearchSummaryResponse,
    ResearchPaperResponse,
    PaperSearchRequest,
    LinkedPaperSummaryRequest,
    TopicRefinementRequest,
    TopicRefinementResponse,
)
from app.services.llm_exceptions import (
    LLMConfigurationError,
    LLMProviderError,
)
from app.models.research_job_papers import research_job_papers
from app.models.research_paper import ResearchPaper
from app.services.paper_retrieval_service import (
    PaperRetrievalError,
    PaperRetrievalService,
)
from app.services.paper_service import PaperService
from app.services.summary_service import save_linked_paper_summary
from app.services.paper_discovery_agent import PaperDiscoveryAgent
from app.services.topic_refinement_agent import TopicRefinementAgent
from app.schemas.research import GapAnalysisRequest, GapAnalysisResponse
from app.services.gap_analysis_agent import GapAnalysisAgent
from app.services.gap_analysis_service import generate_gap_analysis
from app.services.pdf_ingestion import ingest_selected_pdfs, pdf_ingestion_statuses
from app.services.insight_extraction import (
    CitedInsight,
    InsightCitationError,
    passage_storage_available,
    retrieve_and_extract_insights,
)
from app.services.gap_analysis_storage import save_gap_analysis

from sqlalchemy import select, update

from app.models.research_gap_analysis import ResearchGapAnalysis
from app.schemas.research import SavedGapAnalysisResponse
from app.schemas.research import GapReviewRequest
from app.schemas.research import ReportPreferencesUpdate, ReportRequest, ReportResponse
from app.models.research_paper_insights import ResearchPaperInsights
from app.models.research_workflow_run import ResearchWorkflowRun
from app.schemas.research import ReportReviewRequest, ReportReviewResponse
from app.services.report_compilation_agent import ReportCompilationAgent
from app.services.workflow_lock import lock_workflow_request


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/research-jobs",
    tags=["Research Jobs"],
    dependencies=[Depends(require_job_access)],
)


@router.post("/refine-topic", response_model=TopicRefinementResponse)
async def refine_research_topic(request: TopicRefinementRequest) -> TopicRefinementResponse:
    try:
        return await TopicRefinementAgent().refine(request.topic)
    except LLMConfigurationError as exc:
        logger.warning("Topic refinement provider is not configured")
        raise HTTPException(503, "Topic refinement provider is not configured") from exc
    except LLMProviderError as exc:
        logger.warning("Topic refinement failed: %s", exc)
        raise HTTPException(502, "Could not refine the topic. Try again or enter a research question.") from exc


@router.post(
    "",
    response_model=ResearchJobResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_research_job(
    request: ResearchJobCreate,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> ResearchJob:
    job = ResearchJob(
        topic=request.topic,
        search_terms=request.search_terms,
        research_scope=request.research_scope,
        owner_id=account.id,
        status=ResearchJobStatus.PENDING.value,
    )

    try:
        db.add(job)
        db.commit()
        db.refresh(job)

        logger.info(
            "Research job created successfully: %s",
            job.id,
        )

    except SQLAlchemyError:
        db.rollback()

        logger.exception("Failed to create research job")

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create research job",
        )

    return job


@router.get(
    "",
    response_model=list[ResearchJobResponse],
)
def get_research_jobs(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=10, ge=1, le=100),
    job_status: ResearchJobStatus | None = Query(
        default=None,
        alias="status",
    ),
    db: Session = Depends(get_db),
    account: Account = Depends(current_account),
) -> list[ResearchJob]:

    try:
        query = db.query(ResearchJob).filter(ResearchJob.owner_id == account.id)

        if job_status is not None:
            query = query.filter(
                ResearchJob.status == job_status.value
            )

        jobs = (
            query
            .order_by(ResearchJob.id)
            .offset(skip)
            .limit(limit)
            .all()
        )

    except SQLAlchemyError:
        db.rollback()

        logger.exception("Failed to retrieve research jobs")

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve research jobs",
        )

    logger.info(
        "Retrieved %s research jobs (skip=%s, limit=%s, status=%s)",
        len(jobs),
        skip,
        limit,
        job_status.value if job_status else "ALL",
    )

    return jobs

@router.get(
    "/{job_id}",
    response_model=ResearchJobResponse,
)
def get_research_job(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> ResearchJob:

    try:
        job = db.get(ResearchJob, job_id)

    except SQLAlchemyError:
        db.rollback()

        logger.exception("Failed to retrieve research job")

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve research job",
        )

    if job is None:
        logger.warning(
            "Research job not found: %s",
            job_id,
        )

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research job not found",
        )

    logger.info(
        "Research job retrieved successfully: %s",
        job.id,
    )

    return job

@router.put(
    "/{job_id}",
    response_model=ResearchJobResponse,
    status_code=status.HTTP_200_OK,
)
def update_research_job(
    job_id: UUID,
    request: ResearchJobUpdate,
    db: Session = Depends(get_db),
) -> ResearchJob:

    try:
        job = db.get(ResearchJob, job_id)

        if job is None:
            logger.warning(
                "Research job not found for update: %s",
                job_id,
            )

            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Research job not found",
            )

        if request.topic != job.topic:
            if not lock_workflow_request(db, job_id):
                raise HTTPException(409, "Wait for the workflow to finish before changing the question.")
            has_outputs = job.report_markdown or any(
                db.scalar(select(model.job_id).where(model.job_id == job.id).limit(1))
                for model in (ResearchSummary, ResearchGapAnalysis, ResearchWorkflowRun)
            )
            if has_outputs:
                raise HTTPException(409, "Create a new job to change the question once analysis or a report exists.")
        job.topic = request.topic
        if "research_scope" in request.model_fields_set:
            job.research_scope = request.research_scope
        if "search_terms" in request.model_fields_set:
            job.search_terms = request.search_terms

        db.commit()
        db.refresh(job)

        logger.info(
            "Research job updated successfully: %s",
            job.id,
        )

    except SQLAlchemyError:
        db.rollback()

        logger.exception("Failed to update research job")

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update research job",
        )

    return job

@router.patch("/{job_id}/report-preferences", response_model=ReportPreferencesUpdate)
def save_report_preferences(
    job_id: UUID, request: ReportPreferencesUpdate, db: Session = Depends(get_db),
) -> ReportPreferencesUpdate:
    try:
        job = get_research_job(job_id=job_id, db=db)
        job.hidden_report_sections = sorted(request.hidden_report_sections)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to save report preferences for job %s", job_id)
        raise HTTPException(500, "Failed to save report preferences") from exc
    return request


@router.patch("/{job_id}/paper-search-terms", response_model=ResearchJobResponse)
def update_paper_search_terms(
    job_id: UUID,
    request: ResearchJobSearchTermsUpdate,
    db: Session = Depends(get_db),
) -> ResearchJob:
    job = get_research_job(job_id=job_id, db=db)
    job.search_terms = request.search_terms

    try:
        db.commit()
        db.refresh(job)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to save paper search terms for job %s", job_id)
        raise HTTPException(500, "Failed to save paper search terms") from exc

    return job


@router.delete(
    "/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_research_job(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> None:

    try:
        job = db.get(ResearchJob, job_id)

        if job is None:
            logger.warning(
                "Research job not found for deletion: %s",
                job_id,
            )

            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Research job not found",
            )

        if not lock_workflow_request(db, job_id):
            raise HTTPException(409, "Wait for the workflow to finish before deleting this job.")
        db.delete(job)
        db.commit()

        logger.info(
            "Research job deleted successfully: %s",
            job_id,
        )

    except SQLAlchemyError:
        db.rollback()

        logger.exception("Failed to delete research job")

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete research job",
        )

    return None

@router.post(
    "/{job_id}/generate-summary",
    response_model=ResearchSummaryResponse,
    status_code=status.HTTP_200_OK,
)

def generate_research_summary(
    job_id: UUID,
    request: ResearchSummaryRequest,
    db: Session = Depends(get_db),
) -> ResearchSummaryResponse:

    # Step 1: Find the research job
    try:
        job = db.get(ResearchJob, job_id)

    except SQLAlchemyError:
        db.rollback()

        logger.exception(
            "Failed to retrieve research job for summary generation"
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve research job",
        )

    # Step 2: Check whether the job exists
    if job is None:
        logger.warning(
            "Research job not found for summary generation: %s",
            job_id,
        )

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research job not found",
        )

    # Step 3: Generate the summary using ResearchWorkflow
    return _generate_summary(job, request.research_context)


def _generate_summary(
    job: ResearchJob,
    research_context: str,
) -> ResearchSummaryResponse:
    job_id = job.id

    try:
        workflow = ResearchWorkflow()
        summary = workflow.generate_summary(
            topic=job.topic,
            research_context=research_context,
        )
        

    except LLMConfigurationError as exc:
        logger.exception(
            "LLM configuration error for research job: %s",
            job_id,
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="LLM configuration error",
        ) from exc

    except LLMProviderError as exc:
        logger.exception(
            "LLM provider error for research job: %s",
            job_id,
        )

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="LLM provider request failed",
        ) from exc

    except ValueError as exc:
        logger.warning(
            "Invalid summary generation request: %s",
            exc,
        )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    except Exception:
        logger.exception(
            "Unexpected error generating research summary for job: %s",
            job_id,
        )

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate research summary",
        )

    # Step 4: Return the generated summary
    logger.info(
        "Research summary generated successfully for job: %s",
        job_id,
    )

    return ResearchSummaryResponse(
        job_id=job.id,
        topic=job.topic,
        summary=summary,
    )

@router.get(
    "/{job_id}/papers",
    response_model=list[ResearchPaperResponse],
)
def list_research_job_papers(
    job_id: UUID,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[ResearchPaperResponse]:
    try:
        if db.get(ResearchJob, job_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Research job not found",
            )

        papers = PaperService.papers_for_job(db, job_id).offset(skip).limit(limit).all()
        return paper_responses(db, papers)

    except SQLAlchemyError:
        db.rollback()
        logger.exception("Failed to list papers for research job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve research papers",
        )
def paper_responses(db: Session, papers: list[ResearchPaper]) -> list[ResearchPaperResponse]:
    statuses = pdf_ingestion_statuses(db, papers)
    return [
        ResearchPaperResponse.model_validate(paper).model_copy(
            update={"pdf_ingestion_status": statuses[paper.id]}
        )
        for paper in papers
    ]


@router.post("/{job_id}/papers/{paper_id}/pdf:retry", response_model=ResearchPaperResponse)
def retry_paper_pdf(
    job_id: UUID, paper_id: UUID, db: Session = Depends(get_db),
) -> ResearchPaperResponse:
    try:
        paper = PaperService.papers_for_job(db, job_id).filter(ResearchPaper.id == paper_id).one_or_none()
        if paper is None:
            raise HTTPException(404, "Paper is not linked to this research job")
        statuses = ingest_selected_pdfs(db, [paper], force=True)
        response = ResearchPaperResponse.model_validate(paper).model_copy(
            update={"pdf_ingestion_status": statuses[paper.id]}
        )
        db.commit()
        return response
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to check PDF for paper %s", paper_id)
        raise HTTPException(500, "Failed to check PDF") from exc


@router.post(
    "/{job_id}/papers:search",
    response_model=list[ResearchPaperResponse],
)
async def search_research_job_papers(
    job_id: UUID,
    request: PaperSearchRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> list[ResearchPaperResponse]:
    return await discover_job_papers(db, job_id, request, response)


async def discover_job_papers(
    db: Session, job_id: UUID, request: PaperSearchRequest, response: Response,
    *, workflow: ResearchWorkflowRun | None = None,
) -> list[ResearchPaperResponse]:
    job = get_research_job(job_id=job_id, db=db)

    try:
        search_query = job.search_terms or job.topic
        if request.refine_query and job.search_terms is None:
            search_query = await PaperDiscoveryAgent().build_search_query(job.topic)

        retrieval = PaperRetrievalService()
        papers = await retrieval.search_and_save(db=db, topic=search_query, max_results=request.max_results)
        words = search_query.replace('"', '').split()
        if not papers and request.broaden_if_empty and len(words) > 2:
            # Try the leading concepts once and keep the original saved terms.
            broader_query = " ".join(words[:min(3, len(words) - 1)])
            papers = await retrieval.search_and_save(
                db=db, topic=broader_query, max_results=request.max_results,
            )
            response.headers["X-PaperX-Search-Retried"] = "true"
        db.execute(
            update(ResearchJob)
            .where(
                ResearchJob.id == job_id,
                ResearchJob.status == ResearchJobStatus.PENDING.value,
            )
            .values(status=ResearchJobStatus.RUNNING.value)
        )
        unique_papers = {paper.id: paper for paper in papers}
        PaperService.link_papers_to_job(db, job_id, unique_papers.values())
        results = paper_responses(db, list(unique_papers.values()))
        if workflow is not None:
            _lock_workflow_question(db, workflow)
            workflow.stage = "select_papers"
            workflow.retry_count = 0
            workflow.status = "paused"
            if not results:
                workflow.error = "No papers found. Edit the search terms and try another search."
        db.commit()
        return results
    except LLMConfigurationError as exc:
        db.rollback()
        logger.exception("Paper discovery configuration failed for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Paper discovery agent configuration failed",
        ) from exc

    except LLMProviderError as exc:
        db.rollback()
        logger.exception("Paper discovery query generation failed for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate a paper search query",
        ) from exc

    except PaperRetrievalError as exc:
        db.rollback()
        logger.warning("Paper retrieval failed for job %s: %s", job_id, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="All paper retrieval providers failed",
        ) from exc

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to save papers for research job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save research job papers",
        ) from exc
@router.post(
    "/{job_id}/papers:generate-summary",
    response_model=ResearchSummaryResponse,
    status_code=status.HTTP_200_OK,
)
def generate_linked_paper_summary(
    job_id: UUID,
    request: LinkedPaperSummaryRequest | None = None,
    db: Session = Depends(get_db),
) -> ResearchSummaryResponse:
    return prepare_linked_paper_summary(db, job_id, request)


def _lock_workflow_question(db: Session, workflow: ResearchWorkflowRun | None) -> None:
    if workflow is not None:
        topic = db.scalar(select(ResearchJob.topic).where(
            ResearchJob.id == workflow.job_id,
        ).with_for_update())
        if topic != workflow.topic:
            raise HTTPException(409, "The research question changed. Start a new workflow.")


def prepare_linked_paper_summary(
    db: Session, job_id: UUID, request: LinkedPaperSummaryRequest | None,
    *, workflow: ResearchWorkflowRun | None = None,
) -> ResearchSummaryResponse:
    job = get_research_job(job_id=job_id, db=db)
    try:
        papers = PaperService.papers_for_job(db, job_id).all()
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Failed to load papers for research job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve research papers",
        )
    if request is not None:
        selected_ids = request.paper_ids

        if len(selected_ids) != len(set(selected_ids)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected paper IDs must be unique",
            )

        papers_by_id = {paper.id: paper for paper in papers}
        if any(paper_id not in papers_by_id for paper_id in selected_ids):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Every selected paper must be linked to this research job",
            )
        papers = [papers_by_id[paper_id] for paper_id in selected_ids]
    try:
        context = ResearchWorkflow.build_paper_context(papers)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    paper_ids = [paper.id for paper in papers]
    response = _generate_summary(job, context)

    try:
        _lock_workflow_question(db, workflow)
        summary = save_linked_paper_summary(
            db=db,
            job_id=job_id,
            summary=response.summary,
            paper_ids=paper_ids,
        )
        if workflow is not None:
            workflow.summary_id = summary.id
            workflow.stage = "gaps"
            workflow.retry_count = 0
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to save linked-paper summary for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save linked-paper summary",
        ) from exc

    return response
@router.get(
    "/{job_id}/summaries",
    response_model=list[SavedResearchSummaryResponse],
)
def list_research_summaries(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> list[SavedResearchSummaryResponse]:
    job = get_research_job(job_id=job_id, db=db)

    try:
        summaries = db.scalars(
            select(ResearchSummary)
            .where(ResearchSummary.job_id == job_id)
            .order_by(
                ResearchSummary.created_at.desc(),
                ResearchSummary.id.desc(),
            )
        ).all()

        result = []
        for summary in summaries:
            paper_ids = db.scalars(
                select(research_summary_papers.c.paper_id)
                .where(research_summary_papers.c.summary_id == summary.id)
                .order_by(research_summary_papers.c.position)
            ).all()
            result.append(
                SavedResearchSummaryResponse(
                    id=summary.id,
                    job_id=job_id,
                    topic=job.topic,
                    summary=summary.summary,
                    paper_ids=paper_ids,
                    created_at=summary.created_at,
                )
            )
        return result
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to list summaries for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve research summaries",
        ) from exc

@router.post(
    "/{job_id}/papers:analyze-gaps",
    response_model=GapAnalysisResponse,
)
def analyze_research_gaps(
    job_id: UUID,
    request: GapAnalysisRequest,
    db: Session = Depends(get_db),
) -> GapAnalysisResponse:
    return prepare_research_gaps(db, job_id, request)


def prepare_research_gaps(
    db: Session, job_id: UUID, request: GapAnalysisRequest,
    *, workflow: ResearchWorkflowRun | None = None,
) -> GapAnalysisResponse:
    job = get_research_job(job_id=job_id, db=db)

    if len(request.paper_ids) != len(set(request.paper_ids)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected paper IDs must be unique",
        )

    try:
        linked_papers = PaperService.papers_for_job(db, job_id).all()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to load papers for gap analysis: %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve research papers",
        ) from exc

    papers_by_id = {paper.id: paper for paper in linked_papers}
    if any(paper_id not in papers_by_id for paper_id in request.paper_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Every selected paper must be linked to this research job",
        )

    selected_papers = [papers_by_id[paper_id] for paper_id in request.paper_ids]

    try:
        topic = job.topic
        saved_paper_insights = {
            record.paper_id: [CitedInsight.model_validate(insight) for insight in record.insights]
            for record in db.scalars(select(ResearchPaperInsights).where(
                ResearchPaperInsights.job_id == job_id,
                ResearchPaperInsights.topic == topic,
                ResearchPaperInsights.paper_id.in_(request.paper_ids),
            ))
        }
        missing_papers = [paper for paper in selected_papers if paper.id not in saved_paper_insights]
        retrieval_available = bool(missing_papers) and passage_storage_available(db)
        if retrieval_available or not missing_papers:
            if retrieval_available:
                ingest_selected_pdfs(db, missing_papers)
                db.commit()
                missing_ids = [paper.id for paper in missing_papers]
                _, fresh_insights = retrieve_and_extract_insights(db, job_id, topic, missing_ids)
                saved_paper_insights.update({paper_id: [] for paper_id in missing_ids})
                for insight in fresh_insights:
                    saved_paper_insights[insight.paper_id].append(insight)
            insights = [
                insight
                for paper_id in request.paper_ids
                for insight in saved_paper_insights[paper_id]
            ]
            response = from_thread.run(GapAnalysisAgent().run, job_id, topic, insights)
        else:
            ingest_selected_pdfs(db, selected_papers)
            db.commit()
            response = generate_gap_analysis(job_id, topic, selected_papers)
        _lock_workflow_question(db, workflow)
        analysis = save_gap_analysis(db, response, request.paper_ids)
        if workflow is not None:
            workflow.gap_analysis_id = analysis.id
            workflow.stage = "review_gaps"
            workflow.retry_count = 0
        db.commit()
        return response
    except LLMConfigurationError as exc:
        db.rollback()
        logger.exception("Gap analysis configuration failed for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="LLM configuration error",
        ) from exc
    except InsightCitationError as exc:
        db.rollback()
        logger.warning("Unverified citations during gap analysis for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "PaperX could not verify quotes for the selected papers without saved insights. "
                "Open Paper insights to generate or retry them, or select papers with verified insights."
            ),
        ) from exc
    except LLMProviderError as exc:
        db.rollback()
        logger.exception("Gap analysis generation failed for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate a valid gap analysis",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to save gap analysis for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save gap analysis",
        ) from exc
@router.get(
    "/{job_id}/gap-analyses",
    response_model=list[SavedGapAnalysisResponse],
)
def list_gap_analyses(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> list[SavedGapAnalysisResponse]:
    get_research_job(job_id=job_id, db=db)

    try:
        records = db.scalars(
            select(ResearchGapAnalysis)
            .where(ResearchGapAnalysis.job_id == job_id)
            .order_by(
                ResearchGapAnalysis.created_at.desc(),
                ResearchGapAnalysis.id.desc(),
            )
        ).all()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to load gap analyses for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve gap analyses",
        ) from exc

    return [
        SavedGapAnalysisResponse(
            id=record.id,
            job_id=record.job_id,
            topic=record.topic,
            selected_paper_ids=record.selected_paper_ids,
            gaps=record.gaps,
            created_at=record.created_at,
        )
        for record in records
    ]
@router.patch(
    "/{job_id}/gap-analyses/{analysis_id}/review",
    response_model=SavedGapAnalysisResponse,
)
def review_research_gap(
    job_id: UUID,
    analysis_id: UUID,
    request: GapReviewRequest,
    db: Session = Depends(get_db),
) -> SavedGapAnalysisResponse:
    get_research_job(job_id=job_id, db=db)

    try:
        record = db.scalar(
            select(ResearchGapAnalysis)
            .where(
                ResearchGapAnalysis.id == analysis_id,
                ResearchGapAnalysis.job_id == job_id,
            )
            .with_for_update()
        )
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Gap analysis not found",
            )
        if request.gap_index >= len(record.gaps):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Gap index is out of range",
            )

        gaps = [dict(gap) for gap in record.gaps]
        gaps[request.gap_index]["review_status"] = request.review_status
        record.gaps = gaps
        db.commit()
        db.refresh(record)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to review gap in analysis %s", analysis_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to review gap",
        ) from exc

    return SavedGapAnalysisResponse(
        id=record.id,
        job_id=record.job_id,
        topic=record.topic,
        selected_paper_ids=record.selected_paper_ids,
        gaps=record.gaps,
        created_at=record.created_at,
    )
@router.post(
    "/{job_id}/reports:generate",
    response_model=ReportResponse,
)
def generate_research_report(
    job_id: UUID,
    request: ReportRequest,
    db: Session = Depends(get_db),
) -> ReportResponse:
    return prepare_research_report(db, job_id, request)


def prepare_research_report(
    db: Session, job_id: UUID, request: ReportRequest,
    *, workflow: ResearchWorkflowRun | None = None,
) -> ReportResponse:
    job = get_research_job(job_id=job_id, db=db)

    try:
        summary = db.scalar(
            select(ResearchSummary).where(
                ResearchSummary.id == request.summary_id,
                ResearchSummary.job_id == job_id,
            )
        )
        if summary is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Saved summary not found for this job",
            )

        analysis = None
        if request.gap_analysis_id is not None:
            analysis = db.scalar(
                select(ResearchGapAnalysis).where(
                    ResearchGapAnalysis.id == request.gap_analysis_id,
                    ResearchGapAnalysis.job_id == job_id,
                )
            )
            if analysis is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Saved gap analysis not found for this job",
                )

        _lock_workflow_question(db, workflow)
        db.refresh(job, attribute_names=["hidden_report_sections"], with_for_update=True)
        report = ReportCompilationAgent().run(db, job, summary, analysis)
        job.report_markdown = report
        job.report_revision = uuid4()
        job.report_review_status = "pending_review"
        job.status = "COMPLETED"
        if workflow is not None:
            workflow.stage = "report"
            workflow.retry_count = 0
            workflow.status = "completed"
        db.commit()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to load report inputs for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to load report inputs",
        ) from exc

    return ReportResponse(
        job_id=job_id,
        summary_id=summary.id,
        gap_analysis_id=request.gap_analysis_id,
        report=report,
    )
@router.get("/{job_id}/reports/latest")
def get_latest_research_report(
    job_id: UUID,
    db: Session = Depends(get_db),
) -> dict[str, str | None]:
    job = get_research_job(job_id=job_id, db=db)
    return {"report": job.report_markdown}


def _report_review(job: ResearchJob) -> ReportReviewResponse | None:
    if job.report_revision is None:
        return None
    return ReportReviewResponse(
        revision=job.report_revision, status=job.report_review_status, note=job.report_review_note,
    )


@router.get("/{job_id}/reports/review", response_model=ReportReviewResponse | None)
def get_report_review(job_id: UUID, db: Session = Depends(get_db)) -> ReportReviewResponse | None:
    return _report_review(get_research_job(job_id, db))


@router.patch("/{job_id}/reports/review", response_model=ReportReviewResponse)
def review_report(
    job_id: UUID, request: ReportReviewRequest, db: Session = Depends(get_db),
) -> ReportReviewResponse:
    if request.decision == "revision_requested" and request.note is None:
        raise HTTPException(422, "Enter what should change in the report.")

    job = db.scalar(select(ResearchJob).where(ResearchJob.id == job_id).with_for_update())
    if job is None or job.report_revision is None:
        raise HTTPException(404, "Saved report not found")
    if job.report_revision != request.revision or job.report_review_status != "pending_review":
        raise HTTPException(409, "This report draft has changed or has already been reviewed.")

    job.report_review_status = request.decision
    if request.note is not None:
        job.report_review_note = request.note
    db.commit()
    return _report_review(job)
