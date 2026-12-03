import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.routes.insights import get_saved_paper_insights, save_paper_insights
from app.api.routes.research import (
    prepare_linked_paper_summary,
    prepare_research_gaps,
    prepare_research_report,
)
from app.database import SessionLocal, engine
from app.models import ResearchGapAnalysis, ResearchJob, ResearchPaper, ResearchWorkflowRun
from app.schemas.research import GapAnalysisRequest, LinkedPaperSummaryRequest, ReportRequest
from app.services.pdf_ingestion import ingest_selected_pdfs


logger = logging.getLogger(__name__)

# Both the API transaction and the worker use the same PostgreSQL lock key.
LOCK_KEY = "hashtextextended('paperx-workflow:' || :job, 0)"


def lock_workflow_request(db: Session, job_id: UUID) -> bool:
    return db.scalar(text(f"SELECT pg_try_advisory_xact_lock({LOCK_KEY})"), {"job": str(job_id)})


def run_workflow(job_id: UUID) -> None:
    params = {"job": str(job_id)}
    with engine.connect() as lock:
        acquired = lock.scalar(text(f"SELECT pg_try_advisory_lock({LOCK_KEY})"), params)
        lock.commit()
        if not acquired:
            return
        try:
            _run_workflow(job_id)
        finally:
            lock.execute(text(f"SELECT pg_advisory_unlock({LOCK_KEY})"), params)
            lock.commit()


def _run_workflow(job_id: UUID) -> None:
    with SessionLocal() as db:
        run = db.get(ResearchWorkflowRun, job_id)
        if run is None or run.status == "completed":
            return
        try:
            run.status = "running"
            run.error = None
            db.commit()

            _check_question(db, run)
            if run.stage == "insights" and not _process_papers(db, run):
                return

            _check_question(db, run)
            paper_ids = [UUID(task["paper_id"]) for task in run.paper_tasks]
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
                run.status = "failed"
                run.error = _public_error(exc)
                db.commit()


def _check_question(db: Session, run: ResearchWorkflowRun) -> None:
    current_topic = db.scalar(select(ResearchJob.topic).where(ResearchJob.id == run.job_id))
    if current_topic != run.topic:
        raise HTTPException(409, "The research question changed. Start a new workflow.")


def _process_papers(db: Session, run: ResearchWorkflowRun) -> bool:
    tasks = [task.copy() for task in run.paper_tasks]
    remaining = [task for task in tasks if task["status"] != "completed"]
    with ThreadPoolExecutor(max_workers=3) as workers:
        running = {}
        for task in remaining:
            task.update(status="pending", error=None)
        run.paper_tasks = [task.copy() for task in tasks]
        db.commit()
        # Persist running status only when a task is actually submitted to a worker.
        pending = iter(remaining)

        def schedule() -> None:
            task = next(pending, None)
            if task is not None:
                task.update(status="running", attempts=task["attempts"] + 1)
                running[workers.submit(_process_paper, run.job_id, UUID(task["paper_id"]))] = task

        for _ in range(3):
            schedule()
        while running:
            run.paper_tasks = [task.copy() for task in tasks]
            db.commit()
            future = next(as_completed(running))
            task = running.pop(future)
            try:
                task.update(status="completed", insight_count=future.result())
            except Exception as exc:
                logger.warning("Paper workflow task failed for %s in job %s", task["paper_id"], run.job_id)
                task.update(status="failed", error=_public_error(exc))
            schedule()

    run.paper_tasks = tasks
    succeeded = all(task["status"] == "completed" for task in tasks)
    if succeeded:
        run.stage = "summary"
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


def _public_error(exc: Exception) -> str:
    if isinstance(exc, HTTPException) and isinstance(exc.detail, str):
        return exc.detail
    return "The workflow stopped. Resume it to continue from the last saved stage."
