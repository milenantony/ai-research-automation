from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import ResearchJob, ResearchWorkflowRun
from app.services.account_security import require_job_access
from app.services.paper_service import PaperService
from app.services.workflow_runner import lock_workflow_request, run_workflow


router = APIRouter(
    prefix="/research-jobs", tags=["Research Workflow"], dependencies=[Depends(require_job_access)]
)


class WorkflowRequest(BaseModel):
    paper_ids: list[UUID] = Field(min_length=1)


class PaperTaskResponse(BaseModel):
    paper_id: UUID
    status: Literal["pending", "running", "completed", "failed"]
    attempts: int
    insight_count: int | None = None
    error: str | None = None


class WorkflowResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stage: Literal["insights", "summary", "gaps", "review_gaps", "report"]
    status: Literal["queued", "running", "paused", "completed", "failed"]
    paper_tasks: list[PaperTaskResponse]
    error: str | None = None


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
    if run is not None and run.topic == job.topic and run.status != "completed":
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
    return _queue(db, run, background)


def _queue(db: Session, run: ResearchWorkflowRun, background: BackgroundTasks) -> ResearchWorkflowRun:
    run.status = "queued"
    run.error = None
    db.commit()
    background.add_task(run_workflow, run.job_id)
    return run
