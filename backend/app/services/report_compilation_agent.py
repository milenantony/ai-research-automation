from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ResearchGapAnalysis, ResearchJob, ResearchPaperInsights, ResearchSummary, ResearchWorkflowRun
from app.models.research_summary_papers import research_summary_papers
from app.services.paper_service import PaperService
from app.services.report_service import build_report


class ReportCompilationAgent:
    """Assemble a draft from the job's saved evidence and selected summary."""

    def run(
        self, db: Session, job: ResearchJob, summary: ResearchSummary,
        analysis: ResearchGapAnalysis | None,
    ) -> str:
        summary_paper_ids = db.scalars(
            select(research_summary_papers.c.paper_id)
            .where(research_summary_papers.c.summary_id == summary.id)
            .order_by(research_summary_papers.c.position)
        ).all()
        candidate_ids = set(summary_paper_ids)
        if analysis is not None:
            candidate_ids.update(UUID(paper_id) for paper_id in analysis.selected_paper_ids)
        saved_insights = db.scalars(select(ResearchPaperInsights).where(
            ResearchPaperInsights.job_id == job.id,
            ResearchPaperInsights.topic == job.topic,
            ResearchPaperInsights.paper_id.in_(candidate_ids),
        )).all()
        papers = PaperService.papers_for_job(db, job.id).all()
        workflow = db.get(ResearchWorkflowRun, job.id)
        omissions = {}
        if workflow is not None and workflow.topic == job.topic and workflow.summary_id == summary.id:
            omissions = {
                UUID(task["paper_id"]): task["error"]
                for task in workflow.paper_tasks if task["status"] == "omitted"
            }
        return build_report(
            topic=job.topic,
            summary=summary,
            summary_paper_ids=summary_paper_ids,
            analysis=analysis,
            papers=papers,
            omissions=omissions,
            saved_insights=saved_insights,
            hidden_sections=job.hidden_report_sections,
        )
