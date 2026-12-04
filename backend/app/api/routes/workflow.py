from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Account, ResearchJob, ResearchWorkflowRun
from app.schemas.research import ResearchJobCreate, ResearchJobResponse, TopicRefinementRequest, TopicRefinementResponse
from app.services.account_security import current_account, require_job_access
from app.services.paper_service import PaperService
from app.services.workflow_lock import lock_workflow_request
from app.services.workflow_runner import run_workflow


router = APIRouter(
    prefix="/research-jobs", tags=["Research Workflow"], dependencies=[Depends(require_job_access)]
)


class WorkflowRequest(BaseModel):
    paper_ids: list[UUID] = Field(min_length=1)


class PaperTaskResponse(BaseModel):
    paper_id: UUID
    status: Literal["pending", "running", "completed", "failed", "omitted"]
    attempts: int
    insight_count: int | None = None
    error: str | None = None


class WorkflowResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stage: Literal[
        "refine_topic", "review_topic", "discovery", "select_papers", "insights", "summary", "gaps", "review_gaps", "report",
    ]
    status: Literal["queued", "running", "paused", "completed", "failed"]
    paper_tasks: list[PaperTaskResponse]
    can_continue_partial: bool
    topic_suggestions: TopicRefinementResponse | None = None
    error: str | None = None


@router.post("/workflow:start", response_model=ResearchJobResponse, status_code=202)
def start_guided_workflow(
    request: TopicRefinementRequest, background: BackgroundTasks,
    account: Account = Depends(current_account), db: Session = Depends(get_db),
) -> ResearchJob:
    job = ResearchJob(topic=request.topic, owner_id=account.id)
    db.add(job)
    db.flush()
    run = ResearchWorkflowRun(job_id=job.id, topic=job.topic, paper_tasks=[], stage="refine_topic")
    db.add(run)
    _queue(db, run, background)
    return job


@router.post("/{job_id}/workflow:approve-topic", response_model=ResearchJobResponse, status_code=202)
def approve_workflow_topic(
    job_id: UUID, request: ResearchJobCreate, background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> ResearchJob:
    if not lock_workflow_request(db, job_id):
        raise HTTPException(409, "A workflow is already running for this job.")
    job = db.get(ResearchJob, job_id)
    run = db.get(ResearchWorkflowRun, job_id)
    if job is None or run is None or run.stage != "review_topic" or run.topic != job.topic:
        raise HTTPException(409, "This workflow is not waiting for topic approval.")
    job.topic = request.topic.strip()
    if len(job.topic) < 5:
        raise HTTPException(422, "Enter a research question of at least five characters.")
    job.search_terms = request.search_terms
    job.research_scope = request.research_scope
    run.topic = job.topic
    run.stage = "discovery"
    run.topic_suggestions = None
    _queue(db, run, background)
    return job


@router.get("/{job_id}/workflow", response_model=WorkflowResponse | None)
def get_workflow(job_id: UUID, db: Session = Depends(get_db)) -> ResearchWorkflowRun | None:
    run = db.get(ResearchWorkflowRun, job_id)
    job = db.get(ResearchJob, job_id)
    return run if run is not None and job is not None and run.topic == job.topic else None


@router.post("/{job_id}/workflow", response_model=WorkflowResponse, status_code=202)
def start_workflow(
    job_id: UUID, request: WorkflowRequest, background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> ResearchWorkflowRun:
    if not lock_workflow_request(db, job_id):
        raise HTTPException(409, "A workflow is already running for this job.")
    job = db.get(ResearchJob, job_id)
    run = db.get(ResearchWorkflowRun, job_id)
    if job is None:
        raise HTTPException(404, "Research job not found")
    if (
        run is not None and run.topic == job.topic
        and run.status != "completed" and run.stage != "select_papers"
    ):
        raise HTTPException(409, "Resume the existing workflow to continue.")
    linked = {paper.id for paper in PaperService.papers_for_job(db, job_id)}
    if len(set(request.paper_ids)) != len(request.paper_ids) or not set(request.paper_ids) <= linked:
        raise HTTPException(400, "Select unique papers linked to this research job.")

    if run is None:
        run = ResearchWorkflowRun(job_id=job_id)
        db.add(run)
    run.topic = job.topic
    run.paper_tasks = [
        {"paper_id": str(paper_id), "status": "pending", "attempts": 0}
        for paper_id in request.paper_ids
    ]
    run.stage = "insights"
    run.summary_id = None
    run.gap_analysis_id = None
    run.topic_suggestions = None
    return _queue(db, run, background)


@router.post("/{job_id}/workflow:resume", response_model=WorkflowResponse, status_code=202)
def resume_workflow(
    job_id: UUID, background: BackgroundTasks, db: Session = Depends(get_db),
) -> ResearchWorkflowRun:
    if not lock_workflow_request(db, job_id):
        raise HTTPException(409, "The workflow is already running.")
    run = db.get(ResearchWorkflowRun, job_id)
    job = db.get(ResearchJob, job_id)
    if run is None or job is None:
        raise HTTPException(404, "Research workflow not found")
    if run.topic != job.topic:
        raise HTTPException(409, "The research question changed. Start a new workflow.")
    if run.status == "completed":
        return run
    if run.stage in {"review_topic", "select_papers"}:
        raise HTTPException(409, "Complete the current review step to continue.")
    if run.stage == "insights":
        run.paper_tasks = [
            task if task["status"] == "completed" else dict(task, status="pending", retry_count=0, error=None)
            for task in run.paper_tasks
        ]
    return _queue(db, run, background)


@router.post("/{job_id}/workflow:continue-partial", response_model=WorkflowResponse, status_code=202)
def continue_partial_workflow(
    job_id: UUID, background: BackgroundTasks, db: Session = Depends(get_db),
) -> ResearchWorkflowRun:
    if not lock_workflow_request(db, job_id):
        raise HTTPException(409, "The workflow is already running.")
    run = get_workflow(job_id, db)
    if run is None:
        raise HTTPException(404, "Current research workflow not found")
    if not run.can_continue_partial:
        raise HTTPException(409, "Partial completion requires finished paper processing and verified evidence.")

    tasks = [task.copy() for task in run.paper_tasks]
    for task in tasks:
        if task["status"] == "failed":
            task.update(status="omitted", error=task.get("error") or "Paper processing failed.")
        elif not task.get("insight_count"):
            task.update(status="omitted", error="No verified insights were found.")
    run.paper_tasks = tasks
    run.stage = "summary"
    return _queue(db, run, background)


def _queue(db: Session, run: ResearchWorkflowRun, background: BackgroundTasks) -> ResearchWorkflowRun:
    run.status = "queued"
    run.retry_count = 0
    run.retry_at = None
    run.error = None
    db.commit()
    background.add_task(run_workflow, run.job_id)
    return run
