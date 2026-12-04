import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from functools import partial
from uuid import UUID

import httpx
from anyio import from_thread, sleep, to_thread
from fastapi import HTTPException, Response
from google.genai.errors import APIError
from sqlalchemy import or_, select, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.routes.insights import get_saved_paper_insights, save_paper_insights
from app.api.routes.research import (
    discover_job_papers,
    refine_research_topic,
    prepare_linked_paper_summary,
    prepare_research_gaps,
    prepare_research_report,
)
from app.database import SessionLocal, engine
from app.models import ResearchGapAnalysis, ResearchJob, ResearchPaper, ResearchWorkflowRun
from app.schemas.research import (
    GapAnalysisRequest, LinkedPaperSummaryRequest, PaperSearchRequest, ReportRequest, TopicRefinementRequest,
)
from app.services.insight_extraction import InsightCitationError
from app.services.llm_exceptions import LLMConfigurationError, LLMProviderError
from app.services.paper_retrieval_service import PaperRetrievalError
from app.services.pdf_ingestion import ingest_selected_pdfs
from app.services.workflow_lock import LOCK_KEY


logger = logging.getLogger(__name__)
ACTIVE_STATUSES = {"queued", "running"}
BLOCKED_STAGES = {"review_topic", "select_papers"}
RETRY_DELAYS = (2, 4)
RECOVERY_INTERVAL = 1
TRANSIENT_HTTP_STATUSES = {408, 429, 502, 503, 504}


async def recover_workflows() -> None:
    while True:
        await to_thread.run_sync(recover_ready_workflows)
        await sleep(RECOVERY_INTERVAL)


def recover_ready_workflows() -> None:
    try:
        with SessionLocal() as db:
            job_ids = list(db.scalars(select(ResearchWorkflowRun.job_id).where(
                ResearchWorkflowRun.status.in_(ACTIVE_STATUSES),
                ResearchWorkflowRun.stage.not_in(BLOCKED_STAGES),
                or_(ResearchWorkflowRun.retry_at.is_(None), ResearchWorkflowRun.retry_at <= _now()),
            )))
    except SQLAlchemyError:
        logger.exception("Could not scan for interrupted research workflows")
        return

    for job_id in job_ids:
        try:
            run_workflow(job_id)
        except Exception:
            logger.exception("Could not recover research workflow for job %s", job_id)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def run_workflow(job_id: UUID) -> None:
    params = {"job": str(job_id)}
    with engine.connect() as lock:
        try:
            acquired = lock.scalar(text(f"SELECT pg_try_advisory_lock({LOCK_KEY})"), params)
            lock.commit()
            if not acquired:
                return
            try:
                _run_workflow(job_id)
            finally:
                lock.execute(text(f"SELECT pg_advisory_unlock({LOCK_KEY})"), params)
                lock.commit()
        except SQLAlchemyError:
            # A pooled connection must never retain an advisory lock after a failed unlock.
            lock.invalidate()
            raise


def _run_workflow(job_id: UUID) -> None:
    with SessionLocal() as db:
        run = db.get(ResearchWorkflowRun, job_id)
        if (
            run is None or run.status not in ACTIVE_STATUSES or run.stage in BLOCKED_STAGES
            or (run.retry_at is not None and run.retry_at > _now())
        ):
            return
        try:
            run.status = "running"
            run.retry_at = None
            run.error = None
            db.commit()

            _check_question(db, run)
            if run.stage == "refine_topic":
                suggestions = from_thread.run(refine_research_topic, TopicRefinementRequest(topic=run.topic))
                run.topic_suggestions = suggestions.model_dump(mode="json")
                run.stage = "review_topic"
                run.retry_count = 0
                run.status = "paused"
                db.commit()
                return
            if run.stage == "discovery":
                from_thread.run(partial(
                    discover_job_papers, db, job_id,
                    PaperSearchRequest(max_results=5, broaden_if_empty=True), Response(), workflow=run,
                ))
                return
            if run.stage == "insights" and not _process_papers(db, run):
                return

            _check_question(db, run)
            paper_ids = [UUID(task["paper_id"]) for task in run.paper_tasks if task["status"] == "completed"]
            if run.stage == "summary":
                prepare_linked_paper_summary(
                    db, job_id, LinkedPaperSummaryRequest(paper_ids=paper_ids), workflow=run,
                )

            _check_question(db, run)
            if run.stage == "gaps":
                prepare_research_gaps(db, job_id, GapAnalysisRequest(paper_ids=paper_ids), workflow=run)

            _check_question(db, run)
            if run.stage == "review_gaps":
                analysis = db.get(ResearchGapAnalysis, run.gap_analysis_id)
                if analysis is None:
                    raise RuntimeError("Workflow gap analysis is missing")
                if any(gap["review_status"] == "pending" for gap in analysis.gaps):
                    run.status = "paused"
                    db.commit()
                    return
                run.stage = "report"
                run.retry_count = 0
                db.commit()

            if run.stage == "report":
                prepare_research_report(
                    db, job_id,
                    ReportRequest(summary_id=run.summary_id, gap_analysis_id=run.gap_analysis_id),
                    workflow=run,
                )
        except Exception as exc:
            db.rollback()
            logger.exception("Research workflow failed at a checkpoint for job %s", job_id)
            run = db.get(ResearchWorkflowRun, job_id)
            if run is not None:
                run.error = _public_error(exc)
                run.status = "failed"
                run.retry_at = None
                if _is_transient(exc) and run.retry_count < len(RETRY_DELAYS):
                    run.retry_at = _retry_deadline(run.retry_count)
                    run.retry_count += 1
                    run.status = "queued"
                db.commit()


def _check_question(db: Session, run: ResearchWorkflowRun) -> None:
    current_topic = db.scalar(select(ResearchJob.topic).where(ResearchJob.id == run.job_id))
    if current_topic != run.topic:
        raise HTTPException(409, "The research question changed. Start a new workflow.")


def _process_papers(db: Session, run: ResearchWorkflowRun) -> bool:
    tasks = [task.copy() for task in run.paper_tasks]
    pending = iter(task for task in tasks if task["status"] in {"pending", "running"})
    with ThreadPoolExecutor(max_workers=3) as workers:
        running = {}

        def schedule() -> None:
            task = next(pending, None)
            if task is not None:
                task.update(status="running", attempts=task["attempts"] + 1, error=None)
                run.paper_tasks = [item.copy() for item in tasks]
                db.commit()
                running[workers.submit(_process_paper, run.job_id, UUID(task["paper_id"]))] = task

        for _ in range(3):
            schedule()
        while running:
            future = next(as_completed(running))
            task = running.pop(future)
            try:
                task.update(status="completed", insight_count=future.result())
            except Exception as exc:
                logger.warning("Paper workflow task failed for %s in job %s", task["paper_id"], run.job_id)
                task.update(status="failed", error=_public_error(exc, "Paper processing failed."))
                retries = task.get("retry_count", 0)
                if _is_transient(exc) and retries < len(RETRY_DELAYS):
                    task.update(status="pending", retry_count=retries + 1)
                    deadline = _retry_deadline(retries)
                    run.retry_at = max(run.retry_at, deadline) if run.retry_at else deadline
            run.paper_tasks = [item.copy() for item in tasks]
            db.commit()
            schedule()

    run.paper_tasks = tasks
    succeeded = all(task["status"] == "completed" for task in tasks)
    if succeeded:
        run.stage = "summary"
        run.retry_count = 0
    elif run.retry_at is not None:
        run.status = "queued"
    else:
        run.status = "failed"
        run.error = "Some papers could not be processed. Resume to retry unfinished papers."
    db.commit()
    return succeeded


def _process_paper(job_id: UUID, paper_id: UUID) -> int:
    with SessionLocal() as db:
        record = get_saved_paper_insights(job_id, paper_id, db)
        if record is None:
            paper = db.get(ResearchPaper, paper_id)
            ingest_selected_pdfs(db, [paper])
            db.commit()
            record = save_paper_insights(job_id, paper_id, db)
        return len(record.insights)


def _retry_deadline(retries: int) -> datetime:
    return _now() + timedelta(seconds=RETRY_DELAYS[retries])


def _is_transient(exc: BaseException | None) -> bool:
    # Preserve provider status codes through the route and agent exception wrappers.
    http_status = None
    while exc is not None:
        if isinstance(exc, (LLMConfigurationError, InsightCitationError, ValueError)):
            return False
        if isinstance(exc, PaperRetrievalError) and exc.provider_errors:
            return any(_is_transient(error) for error in exc.provider_errors)
        if isinstance(exc, APIError):
            return exc.code in TRANSIENT_HTTP_STATUSES | {500}
        if isinstance(exc, httpx.HTTPStatusError):
            return exc.response.status_code in TRANSIENT_HTTP_STATUSES | {500}
        if isinstance(exc, (httpx.TransportError, TimeoutError, ConnectionError)):
            return True
        if isinstance(exc, DBAPIError):
            sqlstate = getattr(exc.orig, "sqlstate", None) or ""
            return exc.connection_invalidated or sqlstate.startswith("08") or sqlstate in {"40001", "40P01", "57P01"}
        if isinstance(exc, HTTPException) and http_status is None:
            http_status = exc.status_code
        if isinstance(exc, LLMProviderError) and exc.__cause__ is None:
            return False
        exc = exc.__cause__
    return http_status in TRANSIENT_HTTP_STATUSES


def _public_error(
    exc: Exception, fallback: str = "The workflow stopped. Resume it to continue from the last saved stage.",
) -> str:
    if isinstance(exc, HTTPException) and isinstance(exc.detail, str):
        return exc.detail
    return fallback
